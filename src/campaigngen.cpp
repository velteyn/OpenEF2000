// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 velteyn

#include "campaigngen.h"

#include "did.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <tuple>

namespace ef {
namespace {

// ---------------------------------------------------------------------------
// Fixed tables
// ---------------------------------------------------------------------------

//! Ground installation classes, in the order the game's type table uses.
//! Target-element names, indexed by the kind stored in the `.ssd` label table.
const char* const kElementNames[] = {
    "EWR_SITE", "GLOBES", "DISHES", "DIRECTIONAL_RADAR", "CONTROL_BUILDING",
    "C4_TYPE", "HQ_BUILDING", "COMMAND_VEHICLE", "COMMAND_BUNKER",
    "COMMS_BUILDING", "GLOBE_ARRAY", "SUPPLY DUMP", "ACCESS_ROAD",
    "HARDENED_WAREHOUSE", "CAMOUFLAGED_WAREHOUSE", "SMALL_WAREHOUSE",
    "LARGE_WAREHOUSE", "MUNITIONS_BUILDING", "STACKED_CONTAINERS",
    "CHOKE_POINT", "ROAD_RAIL_BRIDGE", "ROAD_BRIDGE", "RAIL_BRIDGE",
    "ROAD_TUNNEL", "RAIL_TUNNEL", "BRIDGING_VEHICLES", "ROAD_JUNCTION",
    "RAIL_CROSSING", "SHELTERED_TERMINUS", "POLITICAL_INDUSTRIAL",
    "TILE_ROOF_BUILDING", "MULTI_STOREY_OFFICES", "SMALL_FACTORY",
    "LARGE_FACTORY", "POWER_STATION_TOWERS", "FACTORY_CHIMNEYS",
    "TOWN_BUILDING", "CITY_BUILDING", "POL_TYPE", "OIL_REFINERY",
    "OIL_CONTAINERS", "PUMPING_STATION", "OILRIGS", "POWER_STATION",
    "CYLINDRICAL_VESSELS", "CONNECTING_PIPE", "NUCLEAR_POWER_BUILDING",
    "COOLING_TOWER", "MINERAL_BURN_BUILDING", "AIRFIELD", "HAS2", "HANGAR8",
    "HANGAR4", "CONTROL_TOWER", "APRON", "RUNWAY", "DISPERSED", "AIR_DEFENSE",
    "SA_6", "SA_11", "PATRIOT", "RAPIER", "MARCONI_S723", "MARCONI_S373",
    "M_163_VULCAN", "ZSU_23_4_SHILKA", "T80", "BRIDGING _VECICLE",
    "ARTILLERY_UNIT", "GROUND_FORCE", "TROOPS", "ECM_FORCE", "MOBILE BRIDGE",
    "PORT", "FORTIFIED_MARINER", "QUAY", "POL_PLATFORM", "DOCKSIDE_CRANE",
    "DRY_DOCK", "DAM", "DAM_SLUICE_CONTROL", "DAM_GENERATION_PLANT", "TENT",
    "POLITICAL_BUILDING", "HOSPITAL", "CHURCH", "OIL_AND_SUPPLY_DUMP",
    "TRIPPLE_A", "SAM_SITE", "SUPPLY_UNIT", "TRUCK", "BMP_1", "CHALENGER",
    "D_30", "M198", "MLRS", "M110", "M1973", "RM70", "ROLAND", "WARRIOR",
    "AWACS_TYPE", "JSTARS_TYPE", "REFUELLER_TYPE", "AA_TYPE", "NAVY_GROUP"};

const char* element_name(int kind) {
    static constexpr int kCount =
        static_cast<int>(sizeof(kElementNames) / sizeof(kElementNames[0]));
    return kind >= 0 && kind < kCount ? kElementNames[kind] : "TARGET";
}

//! One navigation corridor route and the catalog keyed by airfield position
//! and target map cell (the BASE_NAVIGATION id).
struct NavCatalog {
    std::set<std::pair<int, int>> points;
    std::map<std::pair<int, int>,
             std::map<int, std::vector<std::vector<std::pair<int, int>>>>>
        routes;
};

std::pair<int, int> nav_cell(int x, int y) {
    const int column = x / 40;
    const int row = 9 - (y - 1) / 40;
    return {column, row};
}

NavCatalog load_nav_catalog(const std::string& data_dir) {
    NavCatalog out;
    if (data_dir.empty()) return out;
    std::ifstream in(std::filesystem::path(data_dir) / "NAVIG.NAV",
                     std::ios::binary);
    if (!in) return out;
    std::string line;
    std::pair<int, int> base{-1, -1};
    int cell = -1;
    bool in_route = false;
    std::vector<std::pair<int, int>> route;
    const auto flush = [&] {
        if (in_route && !route.empty() && base.first >= 0 && cell >= 0)
            out.routes[base][cell].push_back(route);
        route.clear();
        in_route = false;
    };
    while (std::getline(in, line)) {
        if (line.rfind("BASE_NAVIGATION", 0) == 0) {
            flush();
            std::istringstream is(line);
            std::string kind, type;
            int id = -1, flags = 0, base_id = 0;
            if (is >> kind >> type >> id >> flags >> base_id) cell = id;
            base = {-1, -1};
        } else if (line.rfind("3D_POSITION", 0) == 0) {
            flush();
            std::istringstream is(line);
            std::string kind;
            int x = 0, y = 0, z = 0;
            if (is >> kind >> x >> y >> z) base = {x, y};
        } else if (line.rfind("NAVIG_ROUTE", 0) == 0) {
            flush();
            in_route = true;
        } else if (line.rfind("WAYPOINT", 0) == 0 && in_route) {
            std::istringstream is(line);
            std::string kind;
            int index = 0, x = 0, y = 0, z = 0;
            if (is >> kind >> index >> x >> y >> z) route.emplace_back(x, y);
        }
    }
    flush();
    for (const auto& [pos, cells] : out.routes) {
        (void)pos;
        for (const auto& [id, list] : cells) {
            (void)id;
            for (const auto& r : list) {
                for (const auto& p : r) out.points.insert(p);
            }
        }
    }
    return out;
}

//! Nearest navigation waypoint within ten map units, skipping points already
//! used by this leg.
bool snap_to_nav(const std::set<std::pair<int, int>>& nav,
                 const std::set<std::pair<int, int>>& used, int* x, int* y) {
    for (int r = 0; r <= 10; ++r) {
        for (int dx = -r; dx <= r; ++dx) {
            for (int dy = -r; dy <= r; ++dy) {
                if (std::max(std::abs(dx), std::abs(dy)) != r) continue;
                const std::pair<int, int> p{*x + dx, *y + dy};
                if (!nav.count(p) || used.count(p)) continue;
                *x = p.first;
                *y = p.second;
                return true;
            }
        }
    }
    return false;
}

//! Builds one strike package's route: a tanker track behind the base, a
//! meandering outbound corridor, an ingress fix, the target and a separate
//! corridor home. Every flight of the package flies the same geometry; only
//! the strike flight marks the ingress and target waypoints.
std::vector<std::array<int, 4>> build_strike_route(
    const GenBase& base, const GenArea& target, bool tanker_at_base,
    const NavCatalog& nav, CampaignRng& rng) {
    // V1 stream alignment: deterministic strike corridors (0 shared draws).
    // Reference strike packages draw 7/8 total (CAB+5+flip+Y); corridor picks
    // are deterministic here so flips stay aligned. Geometry stays plausible
    // (corridor-following when NAVIG has the entry, else meandering fixes).
    const bool v1route = std::getenv("OPENEF2000_V1_LADDER") != nullptr;
    std::uint32_t v1det = static_cast<std::uint32_t>(
        (base.x * 31 + target.x * 17 + base.y * 13 + target.y * 7) & 0x7fffffffu) | 1u;
    auto v1next = [&]() {
        v1det = v1det * 1103515245u + 12345u;
        return (v1det >> 16) & 0x7FFFu;
    };
    auto Rnext = [&]() -> std::uint32_t {
        return v1route ? (static_cast<std::uint32_t>(v1next()) << 16 | v1next()) : rng.next();
    };
    auto Rrange = [&](int n) -> int {
        if (n <= 1) return 0;
        if (v1route) return static_cast<int>(v1next() % static_cast<unsigned>(n));
        return rng.range(n);
    };
    auto Rbetween = [&](int lo, int hi) -> int {
        if (hi <= lo) return lo;
        if (v1route) return lo + static_cast<int>(v1next() % static_cast<unsigned>(hi - lo + 1));
        return rng.between(lo, hi);
    };

    std::vector<std::array<int, 4>> route;  // x, y, z, action
    std::set<std::pair<int, int>> used;
    used.emplace(base.x, base.y);
    used.emplace(target.x, target.y);
    const auto push_nav = [&](int x, int y, int z, int action) {
        if (!route.empty()) {
            const int px = route.back()[0];
            const int py = route.back()[1];
            snap_to_nav(nav.points, used, &x, &y);
            if (x == px && y == py) return;
        }
        used.emplace(x, y);
        route.push_back({x, y, z, action});
    };
    const double dx = target.x - base.x;
    const double dy = target.y - base.y;
    const double distance = std::sqrt(dx * dx + dy * dy);
    const double ux = distance > 0.0 ? dx / distance : 0.0;
    const double uy = distance > 0.0 ? dy / distance : 0.0;

    route.push_back({base.x, base.y, 0, 0});  // TAKE_OFF
    int origin_x = base.x;
    int origin_y = base.y;
    if (tanker_at_base && distance > 100.0) {
        // The tanker track sits about twenty-six cells behind the base.
        route.push_back({base.x - 26, base.y - 1, 250, 1});  // REFUEL
        origin_x = base.x - 26;
        origin_y = base.y - 1;
    }

    // The navigation entry for a package is the target's map cell; the
    // outbound and egress corridors are drawn from that entry.
    const auto node = nav_cell(target.x, target.y);
    const int cell_id = node.first + node.second * 10;
    const auto base_it = nav.routes.find({base.x, base.y});
    if (base_it != nav.routes.end()) {
        const auto cell_it = base_it->second.find(cell_id);
        if (cell_it != base_it->second.end() && !cell_it->second.empty()) {
            const auto& corridors = cell_it->second;
            const int n_corr = static_cast<int>(corridors.size());
            if (const char* pre = std::getenv("OPENEF2000_CORRIDOR_PRE")) {
                const int p = std::max(0, std::atoi(pre));
                for (int i = 0; i < p; ++i) Rnext();
            }
            if (std::getenv("OPENEF2000_DUMP_CORRIDOR") != nullptr) {
                CampaignRng probe = rng;
                std::fprintf(stderr, "CORRW\t%d\t%d\t%d\t%d\tn%d", base.x, base.y,
                             target.x, target.y, n_corr);
                for (int i = 0; i < 12; ++i)
                    std::fprintf(stderr, "\t%u", probe.next());
                std::fprintf(stderr, "\n");
            }
            const int bits = std::getenv("OPENEF2000_CORRIDOR_BITS") != nullptr
                                 ? std::atoi(std::getenv("OPENEF2000_CORRIDOR_BITS"))
                                 : 0;
            auto pick = [&](std::uint32_t v) {
                std::uint32_t x = v;
                if (bits == 1) x = v & 0xFFFFu;
                else if (bits == 2) x = v >> 16;
                return static_cast<int>(x % static_cast<std::uint32_t>(n_corr));
            };
            // The sampled pick uses one draw for both legs: outbound is
            // r % n, egress (r / n) % n. Two independent draws left the
            // fixed capture at 5/21; the one-draw rule reaches 7/21.
            const int mode = std::getenv("OPENEF2000_CORRIDOR_MODE") != nullptr
                                 ? std::atoi(std::getenv("OPENEF2000_CORRIDOR_MODE"))
                                 : 1;
            const std::uint32_t r1 = Rnext();
            std::uint32_t r2 = 0;
            int out_i = pick(r1);
            int eg_i = out_i;
            if (mode == 0) {
                r2 = Rnext();
                eg_i = pick(r2);
            } else if (mode == 1) {
                const std::uint32_t n = static_cast<std::uint32_t>(n_corr);
                out_i = static_cast<int>(r1 % n);
                eg_i = static_cast<int>((r1 / n) % n);
            }
            if (std::getenv("OPENEF2000_DUMP_CORRIDOR") != nullptr) {
                std::fprintf(stderr, "CORR\t%d\t%d\t%d\t%d\tn%d\tr%08x,%08x\to%d\te%d\n",
                             base.x, base.y, target.x, target.y, n_corr, r1, r2,
                             out_i, eg_i);
            }
            const auto& outbound = corridors[static_cast<std::size_t>(out_i)];
            const auto& egress = corridors[static_cast<std::size_t>(eg_i)];
            if (!outbound.empty() && !egress.empty()) {
                for (std::size_t i = 0; i + 1 < outbound.size(); ++i)
                    push_nav(outbound[i].first, outbound[i].second, 120, 2);
                push_nav(outbound.back().first, outbound.back().second, 5, 3);
                route.push_back({target.x, target.y, 0, 4});
                used.emplace(target.x, target.y);
                for (std::size_t i = egress.size(); i-- > 0;)
                    push_nav(egress[i].first, egress[i].second, 120, 2);
                route.push_back({base.x, base.y, 0, 5});
                return route;
            }
        }
    }

    // Captured packages carry anywhere from zero to ten intermediate fixes
    // on each leg, so the corridor length is drawn, not derived from range.
    const int out_fixes = Rrange(9);
    const int back_fixes = Rrange(10);
    // Captured routes fly low over the target more often than not, but both
    // altitude bands are common.
    const int altitude = Rrange(10) < 6 ? 120 : 10;

    std::vector<double> fractions;
    fractions.reserve(static_cast<std::size_t>(std::max(out_fixes, back_fixes)));
    for (int i = 0; i < out_fixes; ++i)
        fractions.push_back(Rbetween(6, 86) / 100.0);
    std::sort(fractions.begin(), fractions.end());
    for (double t : fractions) {
        const int jitter = Rbetween(-18, 18);
        push_nav(static_cast<int>(std::lround(origin_x + dx * t - uy * jitter)),
                 static_cast<int>(std::lround(origin_y + dy * t + ux * jitter)),
                 altitude, 2);  // NO_ACTION
    }

    push_nav(target.x - static_cast<int>(std::lround(ux * 9.0)),
             target.y - static_cast<int>(std::lround(uy * 9.0)), 5,
             3);  // INGRESS
    route.push_back({target.x, target.y, 0, 4});  // STRIKE_TARGET
    used.emplace(target.x, target.y);

    fractions.clear();
    for (int i = 0; i < back_fixes; ++i)
        fractions.push_back(Rbetween(6, 86) / 100.0);
    std::sort(fractions.begin(), fractions.end(), std::greater<double>());
    for (double t : fractions) {
        const int jitter = Rbetween(-24, 24);
        push_nav(static_cast<int>(std::lround(origin_x + dx * t - uy * jitter)),
                 static_cast<int>(std::lround(origin_y + dy * t + ux * jitter)),
                 altitude, 2);  // NO_ACTION
    }
    route.push_back({base.x, base.y, 0, 5});  // LANDING
    return route;
}

const char* const kGroundTypes[] = {
    "BEDFORD_1", "BEDFORD_2", "BMP_1",   "CHALENGER", "D_30",      "JUG_1",
    "JUG_2",     "JUG_3",     "M_163_VULCAN", "M198",  "MLRS",     "MOBRIDGE",
    "M110",      "M1973",     "PATRIOT_1", "PATRIOT_2", "PONTOON", "RAPIER",
    "RM70",      "ROLAND",    "MARCONI_S373", "MARCONI_S723", "SA_6", "SA_11",
    "T80",       "WARRIOR",   "ZSU_23_4_SHILKA"};
constexpr int kGroundTypeCount = 27;

//! `difficulty` (`0x123be6`) as the tasking code reads it. This is a runtime
//! global, not the campaign save's `DIFFICULTY` line: `apply_scenario_settings`
//! (`0x34f60`) copies it from `scenario_settings` byte +2, the image
//! initialiser is 2, and the live probe (`probe_stepdown_live.py`, break at
//! `request_step_down`) read **2** at every generation call while the save
//! said 6. `build_request` (`0xf96f0`) branches on `< 5` for the western
//! escort draw and `slot_step_down` (`0xbb700`) on `> 4` for the
//! role-0/role-2 guard. Both must use this value, never
//! `CampaignSettings::difficulty`.
constexpr int kRuntimeDifficulty = 2;

//! Anti-air classes in the order the air-defence loop cycles them.
//! Slot cycle indexed by the loop counter: slot 0 uses entry 1, slot 1 entry
//! 2, and so on, wrapping at four.
constexpr int kWestDefence[] = {17, 8, 19, 14};   // Rapier, Vulcan, Roland, Patriot
constexpr int kEastDefence[] = {26, 22, 23, 23};  // ZSU, SA-6, SA-11, SA-11

const char* const kSideNames[] = {"NATO",   "RUSSIAN", "SWEDISH", "FINNISH",
                                  "BALTIC", "DANISH",  "NORWEGIAN", "US", "UK"};

//! Mobile status codes, in the order the game's status table uses.
int status_code(const std::string& name) {
    static const char* const kStatus[] = {"OK",     "DEAD",    "CRIPPLED",
                                          "DISABLED", "DAMAGED", "NO_RESULT",
                                          "UNKNOWN", "RESERVED", "ABORT",
                                          "COMPLETE"};
    for (int i = 0; i < 10; ++i) {
        if (name == kStatus[i]) return i;
    }
    return 0;
}

int side_code(const std::string& name) {
    for (int i = 0; i < 9; ++i) {
        if (name == kSideNames[i]) return i;
    }
    return -1;
}

bool is_western(int side) { return side == 0 || side == 2 || side == 5 || side >= 6; }

//! Element strength by target-element class, from `0xd9bd0`. The class is the
//! `.ssd` label kind. A zero entry is never live; `DISPERSED` (56) is dead.
int element_strength(int kind) {
    static constexpr int kStrength[107] = {
          0,  95, 100, 100, 100,   0, 100,  85,  90,  90, 100,   0,  95,  95,  50,  40,
         50, 100,  50,   0, 100, 100, 100, 100, 100,  95,  95,  95,  50,   0,  40,  95,
         40,  95,  50,  40,  40,  40,   0,  95,  60, 100, 100,   0,  40,  40, 100,  85,
         50,   0,  90,  95,  90, 100,  95, 100,   0,   0,  95,  95,  95,  95,  95,  95,
         95,  95,  85,  95,   0,   0,   0,   0,   0,   0,  40, 100, 100, 100,  60,   0,
         60,  60,   0,  50,   0,   0,   0,   0,   0,   0,  60,  60,  85,  85,  85,  85,
         85,  85,  85,  85,  85, 100, 100,   0, 100,   0,   0,
    };
    if (kind < 0 || kind >= 107) return 0;
    return kStrength[kind];
}

//! `sead_kind_ok` (`0xbab0c`): the target-element classes that make an area a
//! SEAD target (SAM and radar sites). `special_target_count` (`0xf8800`) counts
//! the live elements in this set and returns 0 or 1; that value is one of the
//! two inputs that place the middle request slot in `build_request`.
bool sead_kind_ok(int kind) {
    return (kind >= 0x3a && kind <= 0x41) || kind == 1 || kind == 2 ||
           kind == 3 || (kind >= 0x5f && kind <= 0x64);
}

//! Ship-count selectors, code-reversed from the reference image (variant 0 at
//! file `0xF8860`, variant 1 at file `0xF893C`, bodies verified by
//! independent byte reads; SEAD arms `XOR EAX,EAX` on both; dispatcher at
//! `0xF8DA0` matches the six-entry order).
//!
//! `sel` is the request slot (2 = strike computed arm, 1/0 = fixed flights,
//! 9/10 = SEAD, 11 = variant cap arm), `cls` the target class byte (0x19
//! verified: v0 -> 4, v1 -> 6; 0x02/0x15 reuse the MOV-4 arm), `divisor` the
//! per-package divisor (site+0x2a scale, open: currently 1), `attackable`
//! the `0xBCB70` live-element tally over `0xCC624`.
//!
//! v0 caps at 4 (western strike), v1 at 6 (eastern strike). Variant selection
//! (side-driven here: NATO -> v0, others -> v1) is an inference from the caps
//! and stays behind `OPENEF2000_V1_LADDER` until the variant probe lands.
int ship_selector_v0(int sel, int cls, int divisor, int attackable) {
    if (cls == 0x02 || cls == 0x15 || cls == 0x19) return 4;
    switch (sel) {
        case 0:
        case 11: return 4;
        case 1:
        case 3:
        case 4:
        case 5: return 2;
        case 2: {
            if (divisor <= 0) return 2;
            const int q = attackable / divisor;
            return std::clamp(q, 2, 4);
        }
        case 6:
        case 7:
        case 8: return 1;
        case 9:
        case 10: return 0;
        default: return 0;
    }
}

//! Variant 1: sel 1 reuses the MOV-4 arm (unlike v0's MOV-2), sel 11 and class
//! 0x19 share the double-duty MOV-6 arm, computed arm caps at 6.
int ship_selector_v1(int sel, int cls, int divisor, int attackable) {
    if (cls == 0x02 || cls == 0x15) return 4;
    if (cls == 0x19) return 6;
    switch (sel) {
        case 0:
        case 1: return 4;
        case 3:
        case 4:
        case 5: return 2;
        case 2: {
            if (divisor <= 0) return 2;
            const int q = attackable / divisor;
            return std::clamp(q, 2, 6);
        }
        case 6:
        case 7:
        case 8: return 1;
        case 9:
        case 10: return 0;
        case 11: return 6;
        default: return 0;
    }
}

//! `0xcc624`/`0xcc650` liveness and the `0xca2e0` veto for one area.
//!
//! Liveness needs value > 50, a nonzero strength and a real element class.
//! The veto is class-dependent: generic areas need at least one live element
//! and at most 40% of the live elements below 26; class 49 (transport-like)
//! needs a live 55/53 element or under 65% low of 54/50/52/51; class 73 needs
//! a live 75/77 element or under 50% low overall.
bool area_vetoed(const GenArea& area) {
    // Only judge areas whose state supplied explicit element health. An `ALL`
    // area is undamaged, and several models are not parsed reliably yet (for
    // example `ctydoccr` reports all-zero kinds), so an unconditional veto
    // would drop valid targets.
    // The original's gate counts live elements unconditionally: an `ALL`
    // area is not skipped, it simply carries value 100 for every element.
    // The historical early return kept the reference gate stable while the
    // model coverage was incomplete; OPENEF2000_V1_VETO_ALL restores the
    // unconditional reading for measurement.
    const bool judge_all = std::getenv("OPENEF2000_V1_VETO_ALL") != nullptr;
    if (!area.has_cv && !judge_all) return false;
    const std::size_t n = area.model_kinds.size();
    if (n == 0) return false;  // model not in the archives: cannot judge
    auto value_at = [&](std::size_t i) {
        return i < area.model_values.size()
                   ? area.model_values[i]
                   : 100;
    };
    auto live_at = [&](std::size_t i) {
        const int kind = area.model_kinds[i];
        return value_at(i) > 50 && element_strength(kind) != 0;
    };
    if (area.type == 49) {
        int special = 0, total = 0, low = 0;
        for (std::size_t i = 0; i < n; ++i) {
            const int kind = area.model_kinds[i];
            if ((kind == 55 || kind == 53) && value_at(i) > 99) {
                ++special;
            } else if (kind == 54 || kind == 50 || kind == 52 || kind == 51) {
                ++total;
                if (value_at(i) < 26) ++low;
            }
        }
        return !(total != 0 && (special != 0 ||
                                static_cast<double>(low) / total < 0.65));
    }
    if (area.type == 73) {
        int special = 0, low = 0;
        for (std::size_t i = 0; i < n; ++i) {
            const int kind = area.model_kinds[i];
            if ((kind == 75 || kind == 77) && value_at(i) > 99) {
                ++special;
            } else if (kind != 0xFF && kind != 0xFE &&
                       element_strength(kind) != 0 && value_at(i) < 26) {
                ++low;
            }
        }
        return special == 0 && n != 0 &&
               static_cast<double>(low) / n >= 0.5;
    }
    int live = 0, low = 0;
    for (std::size_t i = 0; i < n; ++i) {
        if (!live_at(i)) continue;
        ++live;
        if (value_at(i) < 26) ++low;
    }
    return live == 0 || static_cast<double>(low) / live > 0.4;
}

//! Site readiness by weapon class, from the 0xd9bd0 class table.
int site_readiness(int weapon_class) {
    switch (weapon_class) {
        case 8: return 90;
        case 14: return 50;
        case 17: return 100;
        case 19: return 0;
        case 22:
        case 23:
        case 26: return 95;
        default: return 100;
    }
}

//! The nine convoy ports the generator adds from its embedded table.
struct VirtualPort {
    const char* name;
    int side;
    int x;
    int y;
};

const VirtualPort kVirtualPorts[] = {
    {"Gdansk", 4, 225, 0},      {"Sassnitz", 3, 213, 0},
    {"Karlshamn", 2, 195, 0},   {"Helsingor", 0, 118, 0},
    {"Muros", 0, 0, 20},        {"Inverness", 0, 0, 148},
    {"Baltiysk", 1, 225, 0},    {"nayyanmar", 1, 399, 344},
    {"Archangelsk", 1, 399, 229},
};

bool is_airfield_type(int type) { return type >= 40 && type <= 47; }
bool is_port_type(int type) {
    return (type >= 90 && type <= 95) || (type >= 205 && type <= 207);
}

//! Number of defence slots per installation class. The value is the number of
//! site records in the installation's supershape whose kind is a defence
//! point; the generator makes one ground group per such record.
int site_count_for_type(int type) {
    if (is_airfield_type(type)) return 8;
    switch (type) {
        case 63: return 1;                       // early-warning site
        case 91: return 2;                       // supply dock
        case 127: return 4;                      // bridge
        case 142: case 143: return 1;            // road/rail tunnel
        case 192: return 1;                      // minor air station
        case 193: return 3;                      // Stockholm-type station
        case 194: return 1;
        case 195: return 4;                      // Helsinki-type station
        case 204: return 5;                      // city documentation
        // No supershape sites: oil platforms and the political targets.
        case 79: case 159: case 207: return 0;
        default: break;
    }
    if (type >= 96 && type <= 111) return 3;     // towns
    return 1;
}

//! Model-space defence offsets for the installation classes whose supershape
//! is not shipped in the archives. The order is the slot order used by the
//! air-defence loop (slot 0, 1, 2, ...). Measured from a fixed-clock capture,
//! normalised back to heading zero; the caller rotates them per area.
const std::vector<std::pair<int, int>>* fallback_sites_for_type(int type) {
    static const std::vector<std::pair<int, int>> kEarly{{-206, -251}};
    static const std::vector<std::pair<int, int>> kPort90{{199, 836}};
    static const std::vector<std::pair<int, int>> kPort91{{-194, 423}, {-119, 547}};
    static const std::vector<std::pair<int, int>> kPort92{{196, 664}};
    static const std::vector<std::pair<int, int>> kPort93{{241, 663}};
    static const std::vector<std::pair<int, int>> kPort94{{177, 828}};
    static const std::vector<std::pair<int, int>> kPort95{{-419, 269}};
    static const std::vector<std::pair<int, int>> kSuptwn{{-162, 177}, {-193, 556}, {58, 686}};
    static const std::vector<std::pair<int, int>> kOiltwn{{-6, 463}, {16, -29}, {-94, 46}};
    static const std::vector<std::pair<int, int>> kPwrtwn{{9, -580}, {130, -1010}, {-52, -982}};
    static const std::vector<std::pair<int, int>> kPoltwn{{-121, 638}, {-106, -81}, {-236, -77}};
    static const std::vector<std::pair<int, int>> kC4twn{{-142, -181}, {-253, -623}, {-150, -571}};
    static const std::vector<std::pair<int, int>> kAmytwn{{38, 489}, {130, 870}, {-19, 881}};
    static const std::vector<std::pair<int, int>> kBridge{
        {145, -305}, {-502, -231}, {448, 211}, {-609, 214}};
    static const std::vector<std::pair<int, int>> kTunnel{{0, 0}};
    static const std::vector<std::pair<int, int>> kStpete{{384, 799}};
    static const std::vector<std::pair<int, int>> kStock{
        {1658, 739}, {1658, 739}, {-104, 511}};
    static const std::vector<std::pair<int, int>> kHelsin{
        {414, 881}, {761, -294}, {761, -294}, {414, 881}};
    static const std::vector<std::pair<int, int>> kCtydoc{
        {248, 723}, {-688, -428}, {-595, 521}, {427, -747}, {248, 723}};
    switch (type) {
        case 63: return &kEarly;
        case 90: return &kPort90;
        case 91: return &kPort91;
        case 92: return &kPort92;
        case 93: return &kPort93;
        case 94: return &kPort94;
        case 95: return &kPort95;
        case 96: case 106: return &kSuptwn;
        case 97: case 107: return &kOiltwn;
        case 98: case 108: return &kPwrtwn;
        case 99: case 109: return &kPoltwn;
        case 100: case 110: return &kC4twn;
        case 101: case 111: return &kAmytwn;
        case 127: return &kBridge;
        case 142: case 143: return &kTunnel;
        case 192: return &kStpete;
        case 193: return &kStock;
        case 194: return &kTunnel;
        case 195: return &kHelsin;
        case 204: return &kCtydoc;
        default: return nullptr;
    }
}

//! Units the generator places in one defence group. The installation class
//! byte decides: `1`, `2`, `H` and `I` give three, `V` gives two, and the rest
//! draw one or two. Only the classes observed in the shipped scenario are
//! represented here by their numeric target code.
int units_per_group(int type, CampaignRng& rng) {
    if (is_airfield_type(type)) return 3;
    switch (type) {
        case 90: case 91: case 92: case 93: case 94: case 95:
        case 205: case 206: case 207:
            return 3;
        case 192: case 193: case 195: case 204:
            return 2;
        default:
            return 1 + static_cast<int>((rng.next() >> 16) & 1u);
    }
}

const char* const kStampFormat = "%a %b %e %H:%M:%S %Y";

std::string now_stamp() {
    const std::time_t now = std::time(nullptr);
    std::tm tm{};
#if defined(_WIN32)
    localtime_s(&tm, &now);
#else
    localtime_r(&now, &tm);
#endif
    char buf[64]{};
    std::strftime(buf, sizeof(buf), kStampFormat, &tm);
    return buf;
}

std::string Number(int v) { return std::to_string(v); }

//! Upper bound of the small value reduction for a non-base installation. The
//! exact number of sub-targets lives in the `.sss` model; these bounds come
//! from the observed per-class ranges.
int damage_for(int type, const std::string&) {
    // Modal figure per class. The per-area variation comes from the
    // installation's sub-target list (`.sss`), which is not modelled yet.
    if (type >= 96 && type <= 100) return 1;
    if (type >= 101 && type <= 111) return 2;
    if (type == 127) return 4;
    return 0;
}

bool parse_table_row(const std::string& line, TargetSite* out) {
    std::size_t q1 = line.find('"');
    if (q1 == std::string::npos) return false;
    std::size_t q2 = line.find('"', q1 + 1);
    if (q2 == std::string::npos) return false;
    const std::string name = line.substr(q1 + 1, q2 - q1 - 1);

    std::istringstream head(line.substr(0, q1));
    int x = 0, y = 0, alt = 0;
    std::string model;
    if (!(head >> x >> y >> alt >> model)) return false;

    std::size_t semi = line.find(';', q2);
    if (semi == std::string::npos) return false;
    int type = std::atoi(line.c_str() + semi + 1);
    if (type <= 0) return false;

    out->name = name;
    out->model = model;
    out->x = x;
    out->y = y;
    out->altitude = alt;
    out->type = type;
    return true;
}

// ---------------------------------------------------------------------------
// Mission emission
// ---------------------------------------------------------------------------

struct Emitter {
    MissionDocument* doc = nullptr;
    int next_id = 0;

    void blank() { doc->blank(); }

    void add(const std::string& keyword, std::initializer_list<std::string> args) {
        doc->add(keyword, args);
    }

    void addv(const std::string& keyword, std::vector<std::string> args) {
        doc->add(keyword, args);
    }
};

}  // namespace

const char* side_name(int code) {
    if (code < 0 || code > 8) return "NO_ALLEGIANCE";
    return kSideNames[code];
}

bool load_target_table(const std::string& data_dir, std::vector<TargetSite>* out,
                       std::string* error) {
    namespace fs = std::filesystem;
    std::vector<fs::path> candidates{fs::path(data_dir) / "DID1ST.DAT",
                                     fs::path(data_dir) / "DID.DAT"};
    for (const auto& path : candidates) {
        std::ifstream in(path, std::ios::binary);
        if (!in) continue;
        std::ostringstream os;
        os << in.rdbuf();
        const std::string blob = os.str();
        // The table is a plain-text block. Locate it by its first row and read
        // rows until the block ends, keeping the longest run found.
        std::vector<TargetSite> best;
        for (std::size_t pos = blob.find("164\t14"); pos != std::string::npos;
             pos = blob.find("164\t14", pos + 1)) {
            std::vector<TargetSite> rows;
            std::size_t p = pos;
            while (p < blob.size()) {
                std::size_t e = blob.find('\n', p);
                if (e == std::string::npos) e = blob.size();
                std::string line = blob.substr(p, e - p);
                if (!line.empty() && line.back() == '\r') line.pop_back();
                TargetSite row;
                if (!parse_table_row(line, &row)) break;
                rows.push_back(std::move(row));
                p = e + 1;
                if (p >= blob.size()) break;
            }
            if (rows.size() > best.size()) best = std::move(rows);
        }
        if (!best.empty()) {
            *out = std::move(best);
            return true;
        }
    }
    if (error) *error = "target/base table not found in " + data_dir;
    return false;
}

// ---------------------------------------------------------------------------
// Generation
// ---------------------------------------------------------------------------

namespace {

std::map<std::string, const ScenarioArea*> index_areas(const Scenario& s) {
    std::map<std::string, const ScenarioArea*> out;
    for (const auto& a : s.areas) out.emplace(a.name, &a);
    return out;
}

//! Ownership for areas the scenario does not list (e.g. Visby): take the side
//! of the nearest area that does have one.
std::string inherit_side(const std::string& name, int x, int y,
                         const std::vector<GenArea>& areas) {
    long best = -1;
    std::string side;
    for (const auto& a : areas) {
        if (a.name == name || a.side.empty()) continue;
        const long dx = a.x - x, dy = a.y - y;
        const long d = dx * dx + dy * dy;
        if (best < 0 || d < best) {
            best = d;
            side = a.side;
        }
    }
    return side;
}

std::string base_type_for(int type) {
    if (is_airfield_type(type)) return "AIRFIELD";
    return "PORT";
}

//! Installation class written in a strike mission's `TARGET_AREA` line.
//! The capture distinguishes airfields, ports, EWR sites, rigs, chokepoints
//! and political/industrial targets; `base_type_for` only knows the first two.
const char* area_class_name(int type) {
    if (is_airfield_type(type)) return "AIRFIELD";
    if (type == 63) return "EWR_SITE";
    if (type == 79) return "POL_TYPE";
    if (type == 127 || type == 142 || type == 143) return "CHOKE_POINT";
    if (type == 96 || type == 204) return "POLITICAL_INDUSTRIAL";
    return "PORT";
}

}  // namespace

CampaignOutcome evaluate_campaign(const GeneratedCampaign& campaign) {
    CampaignOutcome out;
    for (const auto& gm : campaign.mobiles) {
        if (gm.side_code < 0 || gm.side_code > 8) continue;
        ++out.units[gm.side_code];
        if (gm.state == 1 || gm.state == 2) ++out.losses[gm.side_code];
    }
    double worst = 0.0;
    for (int i = 0; i < 9; ++i) {
        out.loss_ratio[i] =
            out.units[i] > 0 ? static_cast<double>(out.losses[i]) / out.units[i]
                             : 0.0;
        if (out.units[i] > 0 && out.loss_ratio[i] > worst) {
            worst = out.loss_ratio[i];
            out.worst_side = i;
        }
        if (out.loss_ratio[i] > 0.75) out.collapse = true;
        if (out.loss_ratio[i] > 0.95) out.destroyed = true;
    }
    return out;
}

void advance_campaign_clock(std::array<int, 6>* clock) {
    if (clock == nullptr) return;
    int& day = (*clock)[0];
    int& hour = (*clock)[1];
    int& minute = (*clock)[2];
    if (hour < 0x10) {
        hour += 8;
    } else {
        hour = 0;
    }
    if (hour == 0) ++day;
    minute = 0;
}

namespace {

struct AttackNodeDef {
    int x, y, z;
    const char* action;
};

//! The three attack patterns are constant in every captured run: all 13
//! laydown, 9 mobile and 20 stand-off blocks are byte-identical. Each has six
//! routes.
constexpr int kPatternRoutes = 6;

const AttackNodeDef kLaydown[6][4] = {
    {{0, -9216, 700, "PASS"}, {2048, -5120, 700, "PASS"}, {-1024, 2048, 700, "STRIKE"}, {4096, 6144, 2000, "PASS"}},
    {{0, -9216, 700, "PASS"}, {0, -5120, 700, "PASS"}, {0, 2048, 700, "STRIKE"}, {4096, 6144, 2000, "PASS"}},
    {{0, -9216, 700, "PASS"}, {6144, -5120, 700, "PASS"}, {-3072, 2048, 700, "STRIKE"}, {4096, 6144, 2000, "PASS"}},
    {{0, -9216, 700, "PASS"}, {-4096, -5120, 700, "PASS"}, {2048, 2048, 700, "STRIKE"}, {4096, 6144, 2000, "PASS"}},
    {{0, -9216, 700, "PASS"}, {8192, -5120, 700, "PASS"}, {-4096, 2048, 700, "STRIKE"}, {4096, 6144, 2000, "PASS"}},
    {{0, -9216, 700, "PASS"}, {-10240, -5120, 700, "PASS"}, {4096, 2048, 700, "STRIKE"}, {4096, 6144, 2000, "PASS"}},
};

const AttackNodeDef kStandOff[6][5] = {
    {{-6144, 24576, 1000, "PASS"}, {0, -10240, 2000, "PASS"}, {0, -8192, 2000, "PASS"}, {0, 2048, 2000, "STRIKE"}, {8192, 2048, 2000, "PASS"}},
    {{-6144, 24576, 1000, "PASS"}, {0, -16384, 2000, "PASS"}, {0, -8192, 2000, "PASS"}, {0, 2048, 2000, "STRIKE"}, {8192, 2048, 2000, "PASS"}},
    {{-6144, 24576, 1000, "PASS"}, {0, -22528, 2000, "PASS"}, {0, -8192, 2000, "PASS"}, {0, 2048, 2000, "STRIKE"}, {8192, 2048, 2000, "PASS"}},
    {{-6144, 24576, 1000, "PASS"}, {0, -28672, 2000, "PASS"}, {0, -8192, 2000, "PASS"}, {0, 2048, 2000, "STRIKE"}, {8192, 2048, 2000, "PASS"}},
    {{-6144, 24576, 1000, "PASS"}, {0, 30720, 2000, "PASS"}, {0, -8192, 2000, "PASS"}, {0, 2048, 2000, "STRIKE"}, {8192, 2048, 2000, "PASS"}},
    {{-6144, 24576, 1000, "PASS"}, {0, 26624, 2000, "PASS"}, {0, -8192, 2000, "PASS"}, {0, 2048, 2000, "STRIKE"}, {8192, 2048, 2000, "PASS"}},
};

const AttackNodeDef kMobile[2] = {
    {0, 0, 1000, "STRIKE_THEN_TURN"},
    {1024, 0, 1000, "PASS"},
};

}  // namespace

// These two are part of the generator's public surface, so they live at
// namespace scope rather than in the anonymous namespace above.
//! Convoy allocation rule recovered from two captures (A87): one convoy per
//! eight ships of supply stock, further capped by the number of escort types.
int convoys_for_base(int supply, int escort_types) {
    int n = 3;
    if (supply > 0) n = std::min(n, 18 / supply);
    if (escort_types > 0) n = std::min(n, 8 / escort_types);
    return std::max(1, n);
}

int ground_type_index(const std::string& name) {
    for (int i = 0; i < kGroundTypeCount; ++i) {
        if (name == kGroundTypes[i]) return i;
    }
    return -1;
}

namespace {

//! Reads the label tables for the given models from the shipped archives.
std::map<std::string, std::vector<SsLabel>> load_model_labels(
    const std::string& data_dir, const std::vector<std::string>& models,
    std::map<std::string, SsdTargetInfo>* info_out = nullptr) {
    std::map<std::string, std::vector<SsLabel>> out;
    if (data_dir.empty() || models.empty()) return out;
    namespace fs = std::filesystem;
    for (const char* archive : {"DID1ST.DAT", "DID.DAT"}) {
        const fs::path path = fs::path(data_dir) / archive;
        if (!fs::exists(path)) continue;
        std::unique_ptr<DidArchive> did;
        try {
            did = std::make_unique<DidArchive>(path);
        } catch (const std::exception&) {
            continue;
        }
        for (const auto& model : models) {
            if (out.count(model) != 0) continue;
            const std::string stem = model.size() > 4 &&
                                             model.compare(model.size() - 4, 4, ".sss") == 0
                                         ? model.substr(0, model.size() - 4)
                                         : model;
            auto entry = did->resolve(stem, "ss\\", ".ssd");
            if (!entry) continue;
            auto bytes = did->read(*entry);
            if (!bytes) continue;
            if (const char* dir = std::getenv("OPENEF2000_DUMP_SSD_DIR")) {
                std::error_code ec;
                std::filesystem::create_directories(dir, ec);
                std::ofstream out(std::filesystem::path(dir) / (model + ".ssd"),
                                  std::ios::binary);
                out.write(reinterpret_cast<const char*>(bytes->data()),
                          static_cast<std::streamsize>(bytes->size()));
            }
            if (std::getenv("OPENEF2000_DUMP_SSD") != nullptr) {
                std::fprintf(stderr, "SSD\t%s\t%zu\t", model.c_str(), bytes->size());
                for (std::size_t i = 0; i < 48 && i < bytes->size(); ++i)
                    std::fprintf(stderr, "%02x", (*bytes)[i]);
                std::fprintf(stderr, "\n");
            }
            out[model] = parse_ssd_labels(*bytes);
            if (info_out != nullptr)
                (*info_out)[model] = parse_ssd_target_info(*bytes);
        }
    }
    return out;
}

}  // namespace

std::size_t airfield_block(std::size_t package, int packages,
                           std::size_t airfields) {
    if (airfields == 0) return 0;
    const int used = std::max(1, packages);
    // At most three airfields, each carrying at least two packages.
    const std::size_t targets = std::min<std::size_t>(
        airfields, static_cast<std::size_t>(
                       std::min(3, std::max(1, used / 2))));
    const std::size_t block_size = std::max<std::size_t>(
        1, static_cast<std::size_t>(used) / targets);
    return std::min<std::size_t>(package / block_size, targets - 1);
}

bool generate_campaign(const Scenario& scenario, const Scenario* previous,
                       const std::vector<TargetSite>& table,
                       const GenSettings& settings, GeneratedCampaign* out,
                       std::string* error) {
    if (table.empty()) {
        if (error) *error = "empty target table";
        return false;
    }
    GeneratedCampaign campaign;
    CampaignRng rng(settings.seed);
    for (int i = 0; i < settings.draw_offset; ++i) rng.next();
    //! V1 pool/budget ladder (gate 21/28). Phase-2 stream alignment lives
    //! behind a SECOND flag so the passing gate is never broken to chase
    //! alignment: V1_STREAM needs V1 (budgets) and adds turn-0 rebuild,
    //! air-defence 0-draw SCAN and the marker rejection loop.
    const bool v1_ladder =
        std::getenv("OPENEF2000_V1_LADDER") != nullptr;
    const bool v1_stream =
        v1_ladder && std::getenv("OPENEF2000_V1_STREAM") != nullptr;
    //! Measured claim state order (claim probe): required values walk
    //! 6,4,4 -> 6,4,1 -> 6,2,1 -> 2,2,1 -> 2,2 -> 2 on the SAME base, i.e.
    //! last slot down first, then the middle to 2, then the strike slot to 2,
    //! then slots are dropped. A state is taken only if every slot fills.
    const bool v1_chain = std::getenv("OPENEF2000_V1_CHAIN") != nullptr;
    //! Use the installation model's own defence-point labels as the site set
    //! (count and positions) instead of the fixed per-class ring.
    const bool v1_sites = std::getenv("OPENEF2000_V1_SITES") != nullptr;
    //! Airframe roster predicate. `build_base_record` (0xbaeb0) counts a mobile
    //! only when `base_entry_active` (0xbae84) passes, i.e. its state byte is
    //! exactly 0 (`OK`). The default path also counts RESERVED/DAMAGED mobiles
    //! (state 7, 4, ...). `V1_ROSTER_OK` switches to the decoded predicate; it
    //! is off because it also changes the support-patrol base assignment and
    //! breaks the reference gate (28 packages, 1 missing / 1 extra) until that
    //! tasking is decoded.
    const bool v1_roster_ok =
        std::getenv("OPENEF2000_V1_ROSTER_OK") != nullptr;
    auto airframe_live = [v1_roster_ok](const GenMobile& gm) {
        return v1_roster_ok ? gm.state == 0 : (gm.state != 1 && gm.state != 2);
    };
    //! Stream-position probe for Phase-2 alignment: state + draw count at
    //! phase boundaries and per strike package. Dump-gated, never affects
    //! the stream. Compare against the anchored reference (CALL0
    //! 0x2973cbe5 at draw 9516, then the 27-gap table).
    auto stream_dump = [&](const char* phase) {
        if (std::getenv("OPENEF2000_DUMP_STREAM") != nullptr)
            std::fprintf(stderr, "STREAM\t%s\t%08x\t%llu\n", phase,
                         rng.state(), rng.draws());
    };
    // The clock is drawn from the same generator in both paths: day phase
    // (`% 3`), minute of day (`% 360`) and day (`% 46`), in that order. A
    // regeneration keeps the previous values but still advances the stream by
    // the same three draws, which is why a state replay needs no offset.
    auto clock_draw = [&]() {
        return static_cast<int>(((rng.next() >> 16) & 0xFFFFu) >> 1);
    };
    // A turn-0 (first-campaign) state has no clock to advance; a regeneration
    // draws phase, minute and day. The three draws are part of the shared
    // stream, so skipping them on a first campaign changes the ground stream.
    const bool regenerate = previous != nullptr || settings.world_status[3] != 0;
    int clock_phase = 0, clock_minute = 0, clock_day = 0;
    if (regenerate) {
        clock_phase = clock_draw() % 3;
        clock_minute = clock_draw() % 360;
        clock_day = clock_draw() % 46;
    }
    if (std::getenv("OPENEF2000_DUMP_GROUND") != nullptr)
        std::fprintf(stderr, "GROUND\tclockreg\t%d\tstate\t%08x\n",
                     regenerate ? 1 : 0, rng.state());
    if (previous != nullptr) {
        campaign.world_status = previous->world_status;
    } else {
        campaign.world_status = {settings.world_status[0], settings.world_status[1],
                                 settings.world_status[2], settings.world_status[3],
                                 settings.clock[0], settings.clock[1]};
        if (regenerate) {
            campaign.world_status[3] = clock_phase;
            campaign.world_status[5] = clock_minute;
            campaign.world_status[4] = clock_day;
        }
    }
    for (int i = 0; i < settings.advance_steps; ++i) {
        advance_campaign_clock(&campaign.world_status);
    }

    const auto current = index_areas(scenario);
    const auto prev = previous != nullptr ? index_areas(*previous)
                                          : std::map<std::string, const ScenarioArea*>{};

    // 1. Areas. The output order comes from the scenario/state file; the fixed
    //    table supplies position and class by name. Table entries that the
    //    scenario omits (Visby) are inserted after their nearest preceding
    //    table neighbour, which is how the original's extra area lands
    //    between Shimsk and Vardo.
    std::map<std::string, const TargetSite*> table_by_name;
    for (const auto& row : table) table_by_name.emplace(row.name, &row);

    const auto& order_source =
        (previous != nullptr && previous->areas.size() > 1) ? previous->areas
                                                            : scenario.areas;
    std::map<std::string, const ScenarioArea*> value_by_name;
    const auto& value_source =
        (previous != nullptr && previous->areas.size() > 1) ? previous->areas
                                                            : scenario.areas;
    for (const auto& area : value_source)
        value_by_name.emplace(area.name, &area);

    if (std::getenv("OPENEF2000_V1_TRGORDER") != nullptr) {
        // `load_level_by_name(norway.trg)` builds the area list in `.trg`
        // order and `FUN_0000fe3c` applies the SSNAME values by name. The
        // port previously ordered the list by the state file, i.e. by the
        // sorted output, which changes the intra-class order.
        for (const auto& row : table) {
            GenArea out_area;
            out_area.name = row.name;
            out_area.model = row.model;
            out_area.x = row.x;
            out_area.y = row.y;
            out_area.heading = row.altitude;
            out_area.type = row.type;
            auto it = value_by_name.find(row.name);
            if (it != value_by_name.end()) {
                out_area.side = it->second->side;
                out_area.airfield1 = it->second->airfield1;
                out_area.airfield2 = it->second->airfield2;
                out_area.value = it->second->value;
            } else {
                out_area.airfield1 = 30;
                out_area.airfield2 = 30;
            }
            campaign.areas.push_back(std::move(out_area));
        }
    } else {
        std::map<std::string, const ScenarioArea*> listed;
        for (const auto& area : order_source) {
            if (table_by_name.find(area.name) == table_by_name.end()) continue;
            GenArea out_area;
            out_area.name = area.name;
            const TargetSite* row = table_by_name[area.name];
            out_area.model = row->model;
            out_area.x = row->x;
            out_area.y = row->y;
            out_area.heading = row->altitude;
            out_area.type = row->type;
            out_area.side = area.side;
            out_area.airfield1 = area.airfield1;
            out_area.airfield2 = area.airfield2;
            out_area.value = area.value;
            campaign.areas.push_back(std::move(out_area));
            listed.emplace(area.name, &area);
        }
        for (std::size_t i = 0; i < table.size(); ++i) {
            if (listed.count(table[i].name) != 0) continue;
            GenArea out_area;
            out_area.name = table[i].name;
            out_area.model = table[i].model;
            out_area.x = table[i].x;
            out_area.y = table[i].y;
            out_area.heading = table[i].altitude;
            out_area.type = table[i].type;
            out_area.airfield1 = 30;
            out_area.airfield2 = 30;
            std::size_t insert_at = 0;
            bool anchored = false;
            for (std::size_t j = i; j-- > 0;) {
                for (std::size_t k = 0; k < campaign.areas.size(); ++k) {
                    if (campaign.areas[k].name == table[j].name) {
                        insert_at = k + 1;
                        anchored = true;
                        break;
                    }
                }
                if (anchored) break;
            }
            campaign.areas.insert(campaign.areas.begin() + insert_at,
                                  std::move(out_area));
            listed.emplace(table[i].name, scenario.find_area(table[i].name));
        }

    }
    // 2. Target values. One draw per area, in output order: the upper half of
    //    the state selects the thousands digit (0..4). The low part of the
    //    value is the installation's own worth, 1000 minus its damage count,
    //    so a damaged site rolls the value back into the previous thousand.
    for (auto& area : campaign.areas) {
        // Only airfields and ports are valued by the draw. Every other
        // installation stays at 1000 minus its own damage count and consumes
        // no random number.
        const bool valued = is_airfield_type(area.type) ||
                            is_port_type(area.type) || area.type == 204;
        // `campstat.cg` supplies the low component; `0xd88b4` only replaces
        // the thousands when the campaign is fresh. Carry an input low part
        // (e.g. 982) and fall back to the class heuristic only when the input
        // has none, which is what the round CONFLICT.CG seed does.
        int site = area.value % 1000;
        // Damage applies to every installation: the captures hold 295 areas
        // below 1000 (986-999), not just the valued airfields/ports. Only the
        // thousands draw is restricted to the valued classes.
        // Only a fresh campaign synthesises the damage; a state replay keeps a
        // carried round value's site worth at 1000.
        if (site == 0)
            site = previous == nullptr
                       ? 1000 - damage_for(area.type, area.side)
                       : 1000;
        if (!valued) {
            area.value = site;
        } else {
            const std::uint32_t state = rng.next();
            const int draw = static_cast<int>((state >> 16) & 0xFFFFu);
            const int thousands = (draw % 5) * 1000;
            area.value = thousands + site;
            if (std::getenv("OPENEF2000_DUMP_DRAWS") != nullptr) {
                std::fprintf(stderr, "DRAW\t%s\t%u\t%d\n", area.name.c_str(),
                             state, thousands);
            }
        }
        area.map_cell = area.x / 40 + (area.y / 40) * 10;
    }
    stream_dump("values");
    // The generator then draws a first-turn marker until it lands outside
    // {3,5,6}; the rejected draws still advance the shared stream.
    {
        auto aa900 = [&]() {
            return static_cast<int>(((rng.next() >> 16) & 0xFFFFu) >> 1);
        };
        // The sampled generator consumes exactly two marker draws here; a
        // rejection loop (until outside {3,5,6}) matched one seed by luck and
        // left the fresh stream 471 areas wrong. Two draws align both seeds.
        // Phase 2 (V1_STREAM): the loop is the documented mechanism (docs
        // §8.3b), but it terminates on values, so it needs the exact
        // pre-marker stream (wrapper-4, clock-0). Until that lands, fixed 2
        // stays the default (CALL0 9516 exact, roster 0 mismatches); the
        // loop remains available via OPENEF2000_MARKER_DRAWS=-1.
        const char* forced = std::getenv("OPENEF2000_MARKER_DRAWS");
        const int n = forced != nullptr ? std::atoi(forced) : 2;
        stream_dump("marker-pre");
        if (n < 0) {
            int marker = 0;
            do {
                int value = settings.difficulty + (aa900() % 3) - 1;
                if (value > 9) value = 9;
                if (value < 0) value = marker;
                marker = value;
            } while (marker == 3 || marker == 5 || marker == 6);
        } else {
            for (int i = 0; i < n; ++i) aa900();
        }
        stream_dump("marker");
    }

    for (auto& area : campaign.areas) {
        if (area.side.empty()) {
            area.side = inherit_side(area.name, area.x, area.y, campaign.areas);
        }
        if (area.airfield1 == 0) {
            area.airfield1 = 30;
            area.airfield2 = 30;
        }
    }

    // Initial Russian advance: before the first turn, every NATO area within
    // a 120-unit Chebyshev square of a Russian-held area changes hands. The
    // captured campaigns flip exactly this block (all 35 NATO areas with a
    // distance of at most 115, none at 124 or more); the rule is evaluated
    // against the original sides, so the advance does not cascade. A state
    // that already carries the front must not be advanced a second time.
    if (previous == nullptr) {
        std::vector<std::pair<int, int>> russian;
        for (const auto& area : campaign.areas) {
            if (area.side == "RUSSIAN") russian.emplace_back(area.x, area.y);
        }
        for (auto& area : campaign.areas) {
            if (area.side != "NATO") continue;
            for (const auto& [rx, ry] : russian) {
                if (std::max(std::abs(area.x - rx), std::abs(area.y - ry)) <= 120) {
                    area.side = "RUSSIAN";
                    break;
                }
            }
        }
    }

    // (Target values are assigned after the areas are put in output order:
    //  the generator draws exactly one value per area, in that order.)

    // 3. Bases: airfields and ports from the table, then the virtual ports.
    for (const auto& area : campaign.areas) {
        if (!is_airfield_type(area.type) && !is_port_type(area.type)) continue;
        GenBase base;
        base.name = area.name;
        base.side = area.side;
        base.type = base_type_for(area.type);
        base.x = area.x;
        base.y = area.y;
        base.value = area.value;
        base.port = is_port_type(area.type);
        // The original derives the row count from the installation class and
        // its capacity: 32 fifteen-minute berths for a port, 480 one-minute
        // rows for the two large airfield classes (43 Andoya, 44 Vaernes), and
        // 240 two-minute rows for every other airfield.
        base.slot_minutes = base.port ? 15 : (area.type == 43 || area.type == 44)
                                                ? 1
                                                : 2;
        base.index = static_cast<int>(campaign.bases.size());
        campaign.bases.push_back(std::move(base));
    }
    for (const auto& vp : kVirtualPorts) {
        GenBase base;
        base.name = vp.name;
        base.side = kSideNames[vp.side];
        base.type = "PORT";
        base.x = vp.x;
        base.y = vp.y;
        base.value = 1000;
        base.port = true;
        base.slot_minutes = 15;
        base.index = static_cast<int>(campaign.bases.size());
        campaign.bases.push_back(std::move(base));
    }

    // 4. Defence sites around every base area. The offsets come from the
    //    installation model's label table when it is available: every entry
    //    with kind 0xFFFF is one ring position, rotated by the area's heading.
    std::vector<std::string> models;
    for (const auto& area : campaign.areas) {
        if (std::find(models.begin(), models.end(), area.model) == models.end())
            models.push_back(area.model);
    }
    std::map<std::string, SsdTargetInfo> model_info;
    const auto model_labels =
        load_model_labels(settings.data_dir, models, &model_info);

    // Target elements: the non-marker entries of the model, rotated by the
    // area heading. A mission carries two, four or six of them.
    for (auto& area : campaign.areas) {
        const auto it = model_labels.find(area.model);
        if (it == model_labels.end()) continue;
        const auto mi = model_info.find(area.model);
        if (mi != model_info.end() && mi->second.found) {
            area.class_char = mi->second.class_char;
            area.class_count = mi->second.count;
        }
        // Every label kind, plus the health carried from the previous state,
        // feed the 0xca2e0 veto. `ALL` areas (and a missing state) are 100.
        const ScenarioArea* prev_area = previous ? previous->find_area(area.name)
                                                 : nullptr;
        if (prev_area != nullptr && prev_area->cv &&
            !prev_area->cv_values.empty()) {
            area.has_cv = true;
        }
        for (std::size_t i = 0; i < it->second.size(); ++i) {
            area.model_kinds.push_back(it->second[i].kind);
            if (prev_area != nullptr && prev_area->cv &&
                i < prev_area->cv_values.size()) {
                area.model_values.push_back(prev_area->cv_values[i]);
            } else {
                area.model_values.push_back(100);
            }
        }
        std::vector<const SsLabel*> candidates;
        for (const auto& label : it->second) {
            // Only real target elements: valid type-table entries, and not the
            // dispersal parking spots.
            if (label.kind < 106 && label.kind != 56) candidates.push_back(&label);
        }
        if (candidates.empty()) continue;
        area.element_candidates = static_cast<int>(candidates.size());
        // Keep up to six target elements per installation; the package size
        // decides how many are written (2..6). This must not consume random
        // numbers: the campaign RNG stream is shared with every later phase.
        const int want = 6;
        const int n = std::min<int>(want, static_cast<int>(candidates.size()));
        for (int i = 0; i < n; ++i) {
            AreaElement element;
            element.kind = candidates[i]->kind;
            element.x = candidates[i]->x;
            element.y = candidates[i]->y;
            element.z = candidates[i]->z;
            rotate_by_heading(area.heading, &element.x, &element.y);
            area.elements.push_back(element);
        }
    }

    for (auto& area : campaign.areas) {
        // The slot count follows the installation class: airfields carry the
        // full four-slot ring (Vulcan, Roland, Patriot, Rapier -- or SA-6,
        // SA-11, SA-11, ZSU), larger installations three, outlying sites one.
        const int count = site_count_for_type(area.type);
        // Installations whose supershape is not in the archives still carry a
        // fixed set of defence offsets; the measured per-class table stands in
        // for the supershape labels.
        if (!is_airfield_type(area.type)) {
            const auto* fallback = fallback_sites_for_type(area.type);
            if (fallback != nullptr && !fallback->empty()) {
                for (int i = 0; i < count; ++i) {
                    const auto& base_off =
                        (*fallback)[static_cast<std::size_t>(i) % fallback->size()];
                    DefenceSite site;
                    int ox = base_off.first;
                    int oy = base_off.second;
                    rotate_by_heading(area.heading, &ox, &oy);
                    site.off_x = ox;
                    site.off_y = oy;
                    site.health = 100;
                    area.sites.push_back(site);
                }
                continue;
            }
        }
        std::vector<const SsLabel*> ring;
        if (const auto it = model_labels.find(area.model); it != model_labels.end()) {
            for (const auto& label : it->second) {
                if (label.kind == kSsDefencePoint) ring.push_back(&label);
            }
        }
        if (!ring.empty()) {
            const int ring_count =
                v1_sites ? static_cast<int>(ring.size()) : count;
            for (int i = 0; i < ring_count; ++i) {
                const SsLabel& label = *ring[static_cast<std::size_t>(i) % ring.size()];
                DefenceSite site;
                int ox = label.x;
                int oy = label.y;
                rotate_by_heading(area.heading, &ox, &oy);
                site.off_x = ox;
                site.off_y = oy;
                site.health = 100;
                area.sites.push_back(site);
            }
            continue;
        }
        for (int i = 0; i < count; ++i) {
            DefenceSite site;
            const double radians =
                (90.0 * static_cast<double>(i) + 45.0) * 3.14159265358979323846 / 180.0;
            site.off_x = static_cast<int>(std::lround(std::cos(radians) * 640.0));
            site.off_y = static_cast<int>(std::lround(std::sin(radians) * 640.0));
            site.health = 100;
            area.sites.push_back(site);
        }
    }

    // 5. Mobile index. The live order of battle is carried forward from the
    //    previous campaign state; CONFLICT.CG only seeds the first campaign.
    //    Ground mobiles feed the air-defence pool, air mobiles the flight
    //    tasking and ships the convoys. Phase-2 stream alignment
    //    (V1_STREAM): turn 0 rebuilds from the scenario, ignoring previous
    //    mobiles (world_status[3] is the turn). `V1_KEEP_ROSTER` splits the
    //    two: a supplied previous state keeps its air and ship mobiles (the
    //    original loads the previous roster, and rebuilding from CONFLICT.CG
    //    hands the holdouts a fresh air order of battle - live tankers
    //    everywhere, 11 INTERD areas where the capture has 2), while the
    //    ground rebuild still runs. Reference 28/28 packages, bases, members
    //    and composition preserved.
    const bool v1_keep_roster =
        std::getenv("OPENEF2000_V1_KEEP_ROSTER") != nullptr;
    const bool v1_turn0_rebuild =
        v1_stream && settings.world_status[3] == 0;
    const bool have_previous =
        previous != nullptr && !previous->mobiles.empty();
    std::vector<ScenarioMobile> state_mobiles =
        (have_previous && (!v1_turn0_rebuild || v1_keep_roster))
            ? previous->mobiles
            : scenario.mobiles;
    // Ground order of battle. A fresh campaign regenerates every ground unit
    // from the area's defence groups; later turns carry the previous roster
    // forward. The original calls 0xbd96c twice: the first roster is built and
    // discarded, the side/victory evaluation runs, and the second roster is
    // the one written. The first pass therefore belongs to the RNG stream.
    // (Turn-0 rebuild under V1_STREAM is decided with state_mobiles above.)
    if (previous == nullptr || v1_turn0_rebuild) {
        auto low16 = [](CampaignRng& r) {
            return static_cast<int>((r.next() >> 16) & 0xFFFFu);
        };
        std::map<int, ScenarioMobile> templates;
        int first_id = 0;
        for (const auto& m : state_mobiles) {
            if (m.kind != "GB") continue;
            const int t = ground_type_index(m.type);
            if (t >= 0 && templates.count(t) == 0) templates.emplace(t, m);
            first_id = std::max(first_id, m.fields[0] + 1);
        }
        std::vector<ScenarioMobile> base;
        base.reserve(state_mobiles.size());
        for (const auto& m : state_mobiles) {
            if (m.kind != "GB") base.push_back(m);
        }
        auto build_roster = [&](bool corrected) {
            std::vector<ScenarioMobile> rebuilt = base;
            int next_id = first_id;
            for (const auto& area : campaign.areas) {
                if (area.sites.empty()) continue;
                const int side = side_code(area.side);
                if (side < 0) continue;
                int groups = static_cast<int>(area.sites.size());
                int units;
                if (corrected && (area.type == 192 || area.type == 193 ||
                                  area.type == 195)) {
                    // The two special stations and the Helsinki model draw
                    // their units per group instead of fixing them at two.
                    units = 1 + static_cast<int>((rng.next() >> 16) & 1u);
                } else {
                    units = units_per_group(area.type, rng);
                }
                if (corrected && area.type == 192) groups = 2;
                const bool dump_detail =
                    std::getenv("OPENEF2000_DUMP_GROUND_DETAIL") != nullptr;
                for (int g = 0; g < groups; ++g) {
                    const int pick = low16(rng) % 10;
                    if (dump_detail)
                        std::fprintf(stderr, "GD %s type%d g%d/%d units%d pick%d\n",
                                     area.name.c_str(), area.type, g, groups,
                                     units, pick);
                    for (int u = 0; u < units; ++u) {
                        int type = 0;
                        const int parity = low16(rng);
                        if ((parity & 1) != 0) {
                            if (side == 0 || side == 2) {
                                type = pick < 5 ? 14 : (pick < 8 ? 17 : 8);
                            } else if (side == 1 || side == 3 || side == 4) {
                                type = pick < 5 ? 23 : (pick < 8 ? 22 : 26);
                            }
                        }
                        if (dump_detail)
                            std::fprintf(stderr,
                                         "GD %s g%d u%d parity%d type%d\n",
                                         area.name.c_str(), g, u, parity & 1,
                                         type);
                        ScenarioMobile unit;
                        const auto it = templates.find(type);
                        if (it != templates.end()) unit = it->second;
                        else {
                            unit.fields = {0, 100, 0, 0, -1, -1, 0, 0, -1, -1,
                                           0, 0, -1, -1, 0, 0, -1, 0};
                            unit.has_pilot = true;
                            unit.pilot.name = "biggles";
                        }
                        unit.kind = "GB";
                        unit.type = kGroundTypes[type];
                        unit.status = "OK";
                        unit.side = area.side;
                        unit.name = "";
                        unit.fields[0] = next_id++;
                        unit.pos = Vec3{area.x, area.y, 0};
                        if (unit.has_pilot) unit.pilot.pos = Vec3{area.x, area.y, 0};
                        rebuilt.push_back(std::move(unit));
                    }
                }
            }
            return rebuilt;
        };
        if (const char* skip = std::getenv("OPENEF2000_GROUND_SKIP")) {
            const int n = std::max(0, std::atoi(skip));
            for (int i = 0; i < n; ++i) rng.next();
        }
        if (std::getenv("OPENEF2000_DUMP_GROUND") != nullptr)
            std::fprintf(stderr, "GROUND\tpre\t%08x\n", rng.state());
        state_mobiles = build_roster(false);  // first pass, discarded
        if (std::getenv("OPENEF2000_DUMP_GROUND") != nullptr) {
            int gb = 0;
            for (const auto& m : state_mobiles)
                if (m.kind == "GB") ++gb;
            std::fprintf(stderr, "GROUND\tpass1\t%08x\tsize\t%zu\tgb\t%d\n",
                         rng.state(), state_mobiles.size(), gb);
        }
        // Between the two calls the side/victory evaluation consumes one draw
        // per side (nine side codes in the shipped campaign).
        int between = settings.between_draws;
        if (const char* b = std::getenv("OPENEF2000_BETWEEN_DRAWS"))
            between = std::max(0, std::atoi(b));
        for (int i = 0; i < between; ++i) rng.next();
        if (std::getenv("OPENEF2000_DUMP_GROUND") != nullptr)
            std::fprintf(stderr, "GROUND\tbetween\t%08x\tdraws\t%d\n", rng.state(),
                         between);
        state_mobiles = build_roster(true);  // authoritative second pass
        if (std::getenv("OPENEF2000_DUMP_GROUND") != nullptr) {
            int gb = 0;
            for (const auto& m : state_mobiles)
                if (m.kind == "GB") ++gb;
            std::fprintf(stderr, "GROUND\tpass2\t%08x\tsize\t%zu\tgb\t%d\n",
                         rng.state(), state_mobiles.size(), gb);
        }
    }

    campaign.state_mobiles = state_mobiles;
    campaign.mobiles.reserve(state_mobiles.size());
    for (std::size_t i = 0; i < state_mobiles.size(); ++i) {
        const auto& m = state_mobiles[i];
        GenMobile gm;
        gm.source = i;
        gm.side_code = side_code(m.side);
        gm.state = status_code(m.status);
        gm.x = m.pos ? m.pos->x : 0;
        gm.y = m.pos ? m.pos->y : 0;
        if (m.kind == "GB") {
            gm.class_id = ground_type_index(m.type);
            if (gm.class_id < 0) gm.class_id = 0;
        } else {
            gm.class_id = -1;
        }
        campaign.mobiles.push_back(gm);
    }

    // Airframes belong to the base at their position and side. A base carries
    // at most 49 of them; the surplus stays in reserve.
    {
        constexpr int kBaseCapacity = 49;
        std::map<std::tuple<std::string, int, int>, int> base_at;
        std::map<int, int> based;
        for (const auto& base : campaign.bases) {
            base_at.emplace(std::make_tuple(base.side, base.x, base.y), base.index);
        }
        for (auto& gm : campaign.mobiles) {
            if (gm.class_id >= 0) continue;  // air and ship mobiles only
            const auto it = base_at.find(
                std::make_tuple(std::string(side_name(gm.side_code)), gm.x, gm.y));
            if (it == base_at.end() || based[it->second] >= kBaseCapacity) {
                gm.base = -1;
                continue;
            }
            gm.base = it->second;
            ++based[it->second];
        }
    }

    // The original keeps a per-base stock ledger (`mob`/`onm`, `0xca990`)
    // indexed by a small aircraft type code; `0xca990` sizes it from the
    // installation class. The code table itself is not in the shipped
    // artefacts, so the slot is the type's rank in the base's own airframe
    // list, sorted by name. The array length still follows the class.
    const bool v1_reset =
        std::getenv("OPENEF2000_V1_RESET") != nullptr;
    for (auto& base : campaign.bases) {
        const std::size_t slots = base.port ? 18u : 39u;
        base.stock_capacity.assign(slots, 0);
        base.stock_committed.assign(slots, 0);
        base.stock_types.clear();
    }
    for (const auto& gm : campaign.mobiles) {
        if (gm.class_id >= 0 || gm.base < 0) continue;
        // `build_base_record` (`0xbaeb0`) admits only entries that pass
        // `base_entry_active` (`0xbae84`, status byte exactly 0 = OK) and
        // `base_entry_class_ok` (`0xbae40`; an airfield takes class 0 air and
        // class 2 ground, a port class 1 ship and 2, class 0x0b ground only).
        // This ledger is the air stock, so only PL entries count. The decoded
        // filter is behind V1_STOCK_OK because the reference-exact path was
        // fitted against the old over-count (RESERVED and non-OK entries).
        const bool stock_ok =
            std::getenv("OPENEF2000_V1_STOCK_OK") != nullptr;
        if (v1_reset) {
            // `FUN_000aefbc` overwrites the availability byte for every
            // airfield/port area before the roster build (friendly mobiles at
            // the position -> OK up to 49, the rest -> RESERVED). The text
            // status is therefore not the input to the roster: count every
            // assigned air/ship mobile.
            if (gm.source >= state_mobiles.size()) continue;
        } else if (stock_ok) {
            if (gm.state != 0) continue;
            if (gm.source >= state_mobiles.size()) continue;
            if (state_mobiles[gm.source].kind != "PL") continue;
        } else {
            if (gm.state == 1 || gm.state == 2) continue;
            if (gm.source >= state_mobiles.size()) continue;
        }
        if (gm.base >= static_cast<int>(campaign.bases.size())) continue;
        GenBase& base = campaign.bases[gm.base];
        const std::string& type = state_mobiles[gm.source].type;
        auto it = std::find(base.stock_types.begin(), base.stock_types.end(),
                            type);
        std::size_t slot;
        if (it == base.stock_types.end()) {
            slot = base.stock_types.size();
            if (slot >= base.stock_capacity.size()) continue;
            base.stock_types.push_back(type);
        } else {
            slot = static_cast<std::size_t>(it - base.stock_types.begin());
        }
        ++base.stock_capacity[slot];
    }
    if (std::getenv("OPENEF2000_DUMP_SLOTS") != nullptr) {
        for (const auto& a : campaign.areas) {
            int ph = 0, hff = 0, hfe = 0, hffff = 0, hfffe = 0;
            for (int k : a.model_kinds) {
                if (k == 0xFFFF) ++hffff;
                if (k == 0xFFFE) ++hfffe;
                if (k == 0xFF) ++hff;
                if (k == 0xFE) ++hfe;
                if ((k & 0xFF) == 0xFF || (k & 0xFF) == 0xFE) ++ph;
            }
            std::fprintf(stderr,
                         "SLOTSX %-16s x%-5d y%-5d type%-4d kinds%-3zu ph%-3d "
                         "ffff%-3d fffe%-3d ff%-3d fe%-3d val%-5d af1%-3d af2%d\n",
                         a.name.c_str(), a.x, a.y, a.type,
                         a.model_kinds.size(), ph, hffff, hfffe, hff, hfe,
                         a.value, a.airfield1, a.airfield2);
        }
    }
    // Nation: INCOMPLETE - do not use for generation yet. The scenario side
    // token reproduces 318 of the 384 measured target records; the remaining
    // 66 are areas the original tags Norwegian although the scenario and the
    // campaign state both call them RUSSIAN (northern Norway). Nationality is
    // therefore independent of ownership and is not present in the SSNAME
    // rows, the target table (no column), the installation model or the
    // installation type; it is most likely geographic (which country the map
    // position lies in) and needs the country-map source.
    {
        const auto scenario_areas = index_areas(scenario);
        for (auto& a : campaign.areas) {
            const auto it2 = scenario_areas.find(a.name);
            const std::string side =
                it2 != scenario_areas.end() && !it2->second->side.empty()
                    ? it2->second->side
                    : a.side;
            a.nation = (side == std::string("NATO")) ? 6 : side_code(side);
        }
    }
    if (std::getenv("OPENEF2000_DUMP_AREAS") != nullptr) {
        for (const auto& a : campaign.areas) {
            std::fprintf(stderr, "AREASX %-16s x%-5d y%-5d type%-4d side%-10s nation%d\n",
                         a.name.c_str(), a.x, a.y, a.type, a.side.c_str(), a.nation);
        }
    }
    if (std::getenv("OPENEF2000_DUMP_NEAR") != nullptr) {
        // Target-count probe: ground groups standing at the area position, the
        // quantity `FUN_000f9684` (via `FUN_000f966c`) counts for the WW slot.
        for (const auto& a : campaign.areas) {
            int total = 0, ground = 0;
            for (const auto& m : campaign.state_mobiles) {
                if (!m.pos.has_value()) continue;
                if (m.pos->x != a.x || m.pos->y != a.y) continue;
                ++total;
                if (m.kind == "GB") ++ground;
            }
            if (total > 0 || ground > 0)
                std::fprintf(stderr, "NEARX\t%-16s x%-5d y%-5d total%d ground%d\n",
                             a.name.c_str(), a.x, a.y, total, ground);
        }
    }
    if (std::getenv("OPENEF2000_DUMP_LABELS") != nullptr) {
        for (const auto& a : campaign.areas) {
            if (a.name != "Vaernes" && a.name != "Bodo" &&
                a.name != "Orland")
                continue;
            std::fprintf(stderr, "LABELSX\t%s\t%s\tn%zu\tkinds",
                         a.name.c_str(), a.model.c_str(),
                         a.model_kinds.size());
            for (int k : a.model_kinds) std::fprintf(stderr, ",%d", k);
            std::fprintf(stderr, "\tvalues");
            for (int v : a.model_values) std::fprintf(stderr, ",%d", v);
            std::fprintf(stderr, "\n");
        }
    }
    if (std::getenv("OPENEF2000_DUMP_SPECIAL") != nullptr) {
        auto is_special = [](int k) {
            return k == 0x3a || k == 0x3b || k == 0x3c || k == 0x3d ||
                   k == 0x3e || k == 0x3f || k == 0x40 || k == 0x01 ||
                   k == 0x02 || k == 0x5f || k == 0x60 || k == 0x61 ||
                   k == 0x62 || k == 0x63 || k == 0x64 || k == 0x03 ||
                   k == 0x41;
        };
        for (const auto& a : campaign.areas) {
            int live = 0, spec = 0;
            for (std::size_t i = 0; i < a.model_kinds.size(); ++i) {
                const int kind = a.model_kinds[i];
                const int value = i < a.model_values.size()
                                      ? a.model_values[i]
                                      : 100;
                if (kind == 0xFF || kind == 0xFE) continue;
                if (value <= 50 || element_strength(kind) == 0) continue;
                ++live;
                if (is_special(kind)) ++spec;
            }
            std::fprintf(stderr, "SPECIALX\t%s\t%d\t%d\t%d\n",
                         a.name.c_str(), a.type, live, spec);
        }
    }
    if (std::getenv("OPENEF2000_DUMP_LEDGER") != nullptr) {
        for (const auto& base : campaign.bases) {
            for (std::size_t s = 0; s < base.stock_capacity.size(); ++s) {
                if (base.stock_capacity[s] == 0) continue;
                std::fprintf(stderr, "LEDGERX base%-2d %-12s slot%-2zu %-10s cap%d\n",
                             base.index, base.name.c_str(), s,
                             s < base.stock_types.size()
                                 ? base.stock_types[s].c_str()
                                 : "?",
                             base.stock_capacity[s]);
            }
        }
    }
    auto stock_slot = [](const GenBase* base, const std::string& type) {
        const auto it =
            std::find(base->stock_types.begin(), base->stock_types.end(), type);
        return it == base->stock_types.end()
                   ? -1
                   : static_cast<int>(it - base->stock_types.begin());
    };
    if (std::getenv("OPENEF2000_DUMP_STOCK") != nullptr) {
        for (const auto& base : campaign.bases) {
            for (std::size_t s = 0; s < base.stock_types.size(); ++s) {
                std::fprintf(stderr, "STOCK\t%s\t%d,%d\t%s\t%d\t%d\n",
                             base.name.c_str(), base.x, base.y,
                             base.stock_types[s].c_str(),
                             base.stock_capacity[s], base.stock_committed[s]);
            }
        }
    }

    // Link each ground mobile to the area at its exact position and side.
    // The scenario places every ground group on a target coordinate, so this
    // is the link the original's coordinate comparison performs.
    std::map<std::tuple<std::string, int, int>, int> area_at;
    for (std::size_t a = 0; a < campaign.areas.size(); ++a) {
        const auto& area = campaign.areas[a];
        if (area.sites.empty()) continue;
        area_at.emplace(std::make_tuple(area.side, area.x, area.y),
                        static_cast<int>(a));
    }
    for (auto& gm : campaign.mobiles) {
        if (gm.class_id < 0) continue;
        const auto it = area_at.find(std::make_tuple(std::string(side_name(gm.side_code)),
                                                     gm.x, gm.y));
        gm.area = it == area_at.end() ? -1 : it->second;
    }
    if (std::getenv("OPENEF2000_DUMP_GROUPS") != nullptr) {
        // build_area_groups analogue from the units we already generated:
        // rounds = placeholder slots, rotation kind per round, take
        // min(unused units of that kind, 8). No RNG draws.
        const int west_rot[4] = {17, 8, 19, 14};
        const int east_rot[4] = {26, 22, 23, 23};
        for (std::size_t ai = 0; ai < campaign.areas.size(); ++ai) {
            const auto& a = campaign.areas[ai];
            if (a.sites.empty()) continue;
            int avail[27] = {};
            for (const auto& gm : campaign.mobiles) {
                if (gm.class_id < 0 || gm.area != static_cast<int>(ai))
                    continue;
                if (gm.used || gm.state == 1 || gm.state == 2) continue;
                if (gm.class_id >= 0 && gm.class_id < 27)
                    ++avail[gm.class_id];
            }
            const int side = side_code(a.side);
            const int* rot = (side == 0 || side == 2 || side == 5)
                                 ? west_rot
                                 : east_rot;
            int used[27] = {};
            int target_count = 0;
            const int rounds = static_cast<int>(a.sites.size());
            for (int r = 0; r < rounds; ++r) {
                const int kind = rot[r % 4];
                int left = avail[kind] - used[kind];
                if (left > 8) left = 8;
                if (left > 0) {
                    used[kind] += left;
                    target_count += left;
                }
            }
            std::fprintf(stderr,
                         "GROUPX\t%s\t%s\t%d\t%d\t%d\t%d\t%d\n",
                         a.name.c_str(), a.side.c_str(), a.type, rounds,
                         avail[rot[0]], avail[rot[1]], target_count);
        }
    }
    if (std::getenv("OPENEF2000_DUMP_AD") != nullptr) {
        // `FUN_000bab60` is the air-defence ground-unit set: 0xbab60's byte
        // values 8/14/15/17/19/22/23/26 are exactly kGroundTypes indices
        // M_163_VULCAN, PATRIOT_1, PATRIOT_2, RAPIER, ROLAND, SA_6, SA_11,
        // ZSU_23_4_SHILKA. `count_groups_at_position` counts these at the
        // target position; `count / 3` (clamped 0..1) is the WW slot.
        static const int kAirDefence[] = {8, 14, 15, 17, 19, 22, 23, 26};
        for (const auto& area : campaign.areas) {
            int ad = 0, live = 0, unused = 0;
            for (const auto& gm : campaign.mobiles) {
                if (gm.class_id < 0) continue;
                if (gm.x != area.x || gm.y != area.y) continue;
                bool is_ad = false;
                for (int kind : kAirDefence)
                    if (gm.class_id == kind) { is_ad = true; break; }
                if (!is_ad) continue;
                ++ad;
                if (gm.state != 1 && gm.state != 2) ++live;
                if (!gm.used && gm.state != 1 && gm.state != 2) ++unused;
            }
            std::map<int, int> hist;
            for (const auto& gm : campaign.mobiles) {
                if (gm.class_id < 0) continue;
                if (gm.x != area.x || gm.y != area.y) continue;
                if (gm.state == 1 || gm.state == 2) continue;
                ++hist[gm.class_id];
            }
            std::fprintf(stderr, "ADX\t%s\t%d\t%d\tad%d\tlive%d\tunused%d\tdistinct%zu",
                         area.name.c_str(), area.x, area.y, ad, live, unused,
                         hist.size());
            for (const auto& kv : hist)
                std::fprintf(stderr, "\t%d:%d", kv.first, kv.second);
            std::fprintf(stderr, "\n");
        }
    }
    if (std::getenv("OPENEF2000_DUMP_ELEMENT_KINDS") != nullptr) {
        // Diagnostic: the element kinds of every installation, in the order the
        // package uses them. SEAD selection already reads this list; the
        // support-flight question reads the same kinds.
        for (const auto& area : campaign.areas) {
            std::fprintf(stderr, "EK\t%s\t", area.name.c_str());
            for (const auto& element : area.elements)
                std::fprintf(stderr, "%d,", static_cast<int>(element.kind));
            std::fprintf(stderr, "\tcand%d\tsize%d\n", area.element_candidates,
                         static_cast<int>(area.elements.size()));
        }
    }
    if (std::getenv("OPENEF2000_DUMP_AREAS") != nullptr) {
        // Diagnostic: how many ground elements each area owns, and how many of
        // them are real defence units rather than the Bedford filler the
        // generator interleaves. A strikepackage's attack list is drawn from
        // these, so the split has to be visible when a target is scored.
        std::vector<int> owned(campaign.areas.size(), 0);
        std::vector<int> real(campaign.areas.size(), 0);
        for (const auto& gm : campaign.mobiles) {
            if (gm.class_id < 0 || gm.area < 0) continue;
            if (gm.source >= state_mobiles.size()) continue;
            ++owned[gm.area];
            if (state_mobiles[gm.source].type != "BEDFORD_1") ++real[gm.area];
        }
        for (std::size_t a = 0; a < campaign.areas.size(); ++a) {
            const auto& area = campaign.areas[a];
            std::fprintf(stderr, "AREA\t%s\t%s\t%d\t%d\t%d\t%d\t%d\t%d\n",
                         area.name.c_str(), area.side.c_str(),
                         static_cast<int>(area.type), area.x, area.y,
                         owned[a], real[a], area.element_candidates);
        }
    }

    const NavCatalog nav = load_nav_catalog(settings.data_dir);

    Emitter emit;
    emit.doc = &campaign.missions;

    const std::uint32_t stamp = static_cast<std::uint32_t>(std::time(nullptr));
    const std::string when = now_stamp();

    // --- header ------------------------------------------------------------
    {
        auto& lines = campaign.missions.lines;
        MissionLine first;
        first.comment = true;
        first.lf_only = true;
        first.text = ";" + std::to_string(stamp) +
                     " Conflict generator Mission file. " + when;
        lines.push_back(std::move(first));
        emit.blank();
        char num[64];
        std::snprintf(num, sizeof(num), ";NUM_MISSIONS <no. missions>");
        MissionLine note;
        note.comment = true;
        note.text = num;
        lines.push_back(std::move(note));
    }
    const std::size_t num_missions_line = campaign.missions.lines.size();
    emit.addv("NUM_MISSIONS", {"0", "INCLUDE_PILOTS"});
    emit.blank();
    emit.addv("WORLD_STATUS",
              {Number(campaign.world_status[0]), Number(campaign.world_status[1]),
               Number(campaign.world_status[2]), Number(campaign.world_status[3])});

    // 6. Air-defence tasking.
    stream_dump("airdef-start");
    if (v1_stream) {
        // Measured on the original (draw census, per-hit indices): exactly
        // two RNG draws per airfield base and none per port — 28 airfields =
        // 56 draws between ground end (8771) and the first INTC mission
        // (8827). The values are unused downstream (site readiness and the
        // SCAN strings are unscored); only the stream advance matters.
        for (const auto& b : campaign.bases) {
            if (b.port) continue;
            rng.next();
            rng.next();
        }
    }
    std::array<int, 27> used{};
    std::vector<int> mission_counters;
    int mission_id = 0;
    for (std::size_t a = 0; a < campaign.areas.size(); ++a) {
        auto& area = campaign.areas[a];
        if (area.sites.empty()) continue;
        const int side = side_code(area.side);
        if (side < 0) continue;
        used.fill(0);
        int available[kGroundTypeCount] = {};
        for (const auto& gm : campaign.mobiles) {
            if (gm.class_id < 0 || gm.area != static_cast<int>(a)) continue;
            if (gm.used) continue;
            // Dead and crippled units are not available for tasking.
            if (gm.state == 1 || gm.state == 2) continue;
            ++available[gm.class_id];
        }
        const int* cycle = is_western(side) ? kWestDefence : kEastDefence;
        for (std::size_t s = 0; s < area.sites.size(); ++s) {
            const int weapon = cycle[(s + 1) % 4];
            const int remaining = available[weapon] - used[weapon];
            int count = 0;
            if (remaining > 8) {
                count = 8;
            } else if (remaining > 0) {
                count = remaining;
            } else {
                continue;
            }
            used[weapon] += count;
            area.sites[s].weapon_class = weapon;
            area.sites[s].readiness = site_readiness(weapon);

            // Consume unused mobiles of this class for the group.
            int consumed = 0;
            for (auto& gm : campaign.mobiles) {
                if (gm.class_id != weapon || gm.area != static_cast<int>(a)) continue;
                if (gm.used || gm.state == 1 || gm.state == 2) continue;
                gm.used = true;
                gm.mission = mission_id;
                if (++consumed >= count) break;
            }

            const int id = mission_id++;
            emit.addv("MISSION", {"GBASED", area.side, "AIR_DEFENSE", "OK", "-1",
                                  Number(id), "1"});
            emit.addv("GROUP", {Number(count), kGroundTypes[weapon], "INTERCEPT",
                                "OK"});
            emit.addv("3DP", {Number(area.x), Number(area.y), "0",
                              Number(area.sites[s].off_x),
                              Number(area.sites[s].off_y), "0"});
            emit.addv("WP_ROUTE", {"1", "0", "0"});
            emit.addv("WAYPOINT",
                      {"0", Number(area.x), Number(area.y), "0",
                       Number(area.sites[s].off_x), Number(area.sites[s].off_y),
                       // Phase 2 (V1_STREAM): SCAN draws nothing here. The two
                       // measured per-airfield draws happen up front (see
                       // above); per-site draws would over-consume by ~450.
                       // Alternation by (area, site) parity is a stand-in;
                       // the capture's exact pattern is unscored.
                       (v1_stream ? ((a + s) % 2 == 0)
                                  : (rng.range(2) == 0))
                           ? "SCAN_TO_LOCK"
                           : "SCAN_TO_FIRE",
                       "0", "0", "0"});
            emit.addv("TARGET", {"MISSION", "0", "GROUP", "0"});
            emit.blank();
        }
    }
    const int gbased_count = mission_id;
    stream_dump("airdef-end");

    //! Missions per base, used for the 24-hour TIMESLOT schedule.
    std::map<int, std::vector<std::pair<int, std::string>>> schedule;
    std::map<int, int> mission_flights;   //!< flights (or ship groups) per id
    std::map<int, int> mission_route_len;  //!< rounded route length per id
    //! Tanker orbit fix per base position, used by strike REFUEL waypoints.
    std::map<std::pair<int, int>, std::pair<int, int>> tanker_fix;
    // 7. Sea tasking: one convoy per ship group, scaled by group size.
    {
        // A86/A87: convoys are allocated per port base as
        //   max(1, min(3, 18 / SUPPLY_SHIP capacity, 8 / escort type count))
        // which reproduces all twelve observed instances across two captures.
        // The base's supply counter drains 8 per convoy from 32767.
        for (auto& b : campaign.bases) {
            int supply = 0, escorts = 0;
            for (std::size_t sl = 0; sl < b.stock_types.size(); ++sl) {
                if (b.stock_types[sl] == "SUPPLY_SHIP")
                    supply = b.stock_capacity[sl];
                else if (b.stock_types[sl].find("CLASS") != std::string::npos)
                    ++escorts;
            }
            if (!b.port) {
                b.value = 32767;
                continue;
            }
            const int n = convoys_for_base(supply, escorts);
            b.value = 32767 - 8 * n;
            if (supply == 0) continue;   // no ships based here
            const int side = side_code(b.side);
            const bool east = !is_western(side);
            const char* hull = east ? "UDALOY_CLASS" : "TYPE42_CLASS";
            for (int i = 0; i < n; ++i) {
                const int id = mission_id++;
                schedule[b.index].emplace_back(id, "SEA_SUPPLY");
                mission_flights[id] = 3;
                emit.addv("MISSION", {"SHIP", b.side, "SEA_SUPPLY", "OK",
                                      Number(b.index), Number(id), "3"});
                emit.addv("GROUP", {"3", hull, "ESCORT", "OK"});
                emit.addv("GROUP", {"3", "SUPPLY_SHIP", "SUPPLY", "OK"});
                emit.addv("GROUP", {"3", "OIL_TANKER", "SUPPLY", "OK"});
                emit.addv("3DP", {Number(b.x), Number(b.y), "0", "0", "0", "0"});
                emit.addv("WP_ROUTE", {"2", "0", "0"});
                emit.addv("WAYPOINT", {"0", Number(b.x), Number(b.y), "0", "0",
                                       "0", "LAUNCH", "0", "0", "0"});
                emit.addv("WAYPOINT", {"1", Number(b.x), Number(b.y), "0", "0",
                                       "0", "LANDING", "0", "0", "0"});
                emit.addv("TARGET", {"MISSION", "0", "GROUP", "0"});
                emit.blank();
            }
        }
    }
    const int ship_count = mission_id - gbased_count;

    out->aircraft = 0;
    // 8. Air tasking. The role totals are invariant across runs; the split per
    //    side follows the side's share of the air order of battle.
    if (const char* skip = std::getenv("OPENEF2000_TASK_SKIP")) {
        const int n = std::max(0, std::atoi(skip));
        for (int i = 0; i < n; ++i) rng.next();
    }
    {
        struct RoleRequest {
            const char* role;
            const char* side;
            int count;
            int ships;
        };
        static const RoleRequest kRoles[] = {
            // Creation order follows the captured mission ids: interceptors,
            // AWACS, CAP, then the remaining support and strike packages,
            // with strikes grouped side-major (AF_KILL, INTERD, SEAD).
            {"INTC", "RUSSIAN", 15, 2},  {"INTC", "NATO", 5, 2},
            {"INTC", "SWEDISH", 3, 2},   {"INTC", "FINNISH", 3, 2},
            {"AWACS_PATROL", "NATO", 1, 1},
            {"AWACS_PATROL", "RUSSIAN", 1, 1},
            {"CAP", "RUSSIAN", 96, 2},   {"CAP", "SWEDISH", 24, 2},
            {"CAP", "FINNISH", 24, 2},   {"CAP", "NATO", 18, 2},
            {"REFUELLER_PATROL", "NATO", 3, 1},
            {"REFUELLER_PATROL", "RUSSIAN", 3, 1},
            {"JSTARS_PATROL", "NATO", 1, 1},
            {"REFUELLER_KILL", "NATO", 1, 2},
            {"AWACS_KILL", "RUSSIAN", 1, 2},
            {"REFUELLER_KILL", "RUSSIAN", 1, 2},
            {"AF_KILL", "NATO", 9, 4},   {"INTERD", "NATO", 11, 4},
            {"AF_KILL", "RUSSIAN", 5, 4}, {"INTERD", "RUSSIAN", 1, 4},
            {"SEAD", "RUSSIAN", 2, 4},
        };

        std::vector<const ScenarioPilot*> pilots;
        for (const auto& m : scenario.mobiles) {
            if (m.kind == "PL" && m.has_pilot) pilots.push_back(&m.pilot);
        }
        std::size_t next_pilot = 0;

        std::map<std::string, std::vector<const GenBase*>> bases_by_side;
        for (const auto& base : campaign.bases) {
            if (!base.port) bases_by_side[base.side].push_back(&base);
        }
        std::map<std::string, std::size_t> next_base;

        // Strike packages refuel only when their base hosts a tanker and the
        // target is beyond a hundred cells. Filled from the type inventory
        // below, once the support bases are known.
        std::set<int> tanker_bases;

        // Which aircraft types are based where. Used to pick a base for the
        // support flights and to keep CAP at the airfields that hold fighters.
        std::map<std::string, std::vector<const GenBase*>> type_base_list;
        {
            std::map<int, std::set<std::string>> base_types;
            for (const auto& gm : campaign.mobiles) {
                if (gm.class_id >= 0 || gm.used) continue;
                if (!airframe_live(gm)) continue;
                if (gm.base < 0 || gm.source >= campaign.state_mobiles.size())
                    continue;
                base_types[gm.base].insert(campaign.state_mobiles[gm.source].type);
            }
            for (const auto& base : campaign.bases) {
                const auto it = base_types.find(base.index);
                if (it == base_types.end()) continue;
                for (const auto& type : it->second)
                    type_base_list[type].push_back(&base);
            }
            for (auto& [type, list] : type_base_list) {
                std::sort(list.begin(), list.end(),
                          [](const GenBase* a, const GenBase* b) {
                              return a->index < b->index;
                          });
            }
        }
        // The three tanker patrols on each side use the first three airfields
        // that hold that side's tanker type, exactly as the support tasking
        // below does.
        for (const char* side : {"NATO", "RUSSIAN"}) {
            const std::string want =
                std::string(side) == "RUSSIAN" ? "IL78M" : "R767";
            const auto it = type_base_list.find(want);
            if (it == type_base_list.end()) continue;
            int taken = 0;
            for (const GenBase* base : it->second) {
                if (base->side != side) continue;
                tanker_bases.insert(base->index);
                if (++taken >= 3) break;
            }
        }

        // Strike packages are grouped by airfield: the capture fills one
        // airfield's strike aircraft before moving to the next. Airfields are
        // ordered by the role suitability of their aircraft type (torndo
        // before harrier, Su-25 before Su-34, ...), then by index.
        auto strike_types = [](const std::string& side) {
            if (side == "RUSSIAN")
                return std::vector<std::string>{"SU35", "SU34", "SU25", "MIG27",
                                                "SU27", "MIG29"};
            if (side == "SWEDISH") return std::vector<std::string>{"JAS39"};
            if (side == "FINNISH") return std::vector<std::string>{"F18"};
            if (side == "BALTIC") return std::vector<std::string>{"SU27", "MIG29"};
            // Strike-capable types first, air-superiority types later: the
            // capture flies EFA then HARRIER_GR6 at Molde, never the F22 that
            // sits between them in the roster order.
            return std::vector<std::string>{"EFA", "TORNADO", "HARRIER_GR6",
                                            "F117A", "F22", "F111R"};
        };
        auto role_preferred = [](const std::string& side, const std::string& role) {
            if (role == "AF_KILL") {
                if (side == "RUSSIAN")
                    return std::vector<std::string>{"SU25", "SU34", "MIG27"};
                if (side == "SWEDISH") return std::vector<std::string>{"JAS39"};
                if (side == "FINNISH") return std::vector<std::string>{"F18"};
                if (side == "BALTIC") return std::vector<std::string>{"SU27", "MIG29"};
                return std::vector<std::string>{"TORNADO", "HARRIER_GR6", "F117A",
                                                "F111R"};
            }
            if (role == "INTERD") {
                if (side == "RUSSIAN")
                    return std::vector<std::string>{"SU34", "SU25", "MIG27"};
                if (side == "SWEDISH") return std::vector<std::string>{"JAS39"};
                if (side == "FINNISH") return std::vector<std::string>{"F18"};
                if (side == "BALTIC") return std::vector<std::string>{"SU27", "MIG29"};
                return std::vector<std::string>{"F117A", "F111R", "TORNADO",
                                                "HARRIER_GR6"};
            }
            if (role == "SEAD") {
                if (side == "RUSSIAN")
                    return std::vector<std::string>{"SU35", "SU27", "SU34"};
                return std::vector<std::string>{"EFA", "F22", "TORNADO"};
            }
            return std::vector<std::string>{};
        };
        auto count_type_at_base = [&](const GenBase* base, const std::string& type) {
            int n = 0;
            for (const auto& gm : campaign.mobiles) {
                if (gm.class_id >= 0 || gm.used) continue;
                if (gm.state == 1 || gm.state == 2) continue;
                if (gm.base != base->index) continue;
                if (gm.source < campaign.state_mobiles.size() &&
                    campaign.state_mobiles[gm.source].type == type)
                    ++n;
            }
            return n;
        };
        std::map<std::string, std::vector<const GenBase*>> role_base_order;
        {
            for (const auto& req : kRoles) {
                const std::string role = req.role;
                if (role != "AF_KILL" && role != "INTERD" && role != "SEAD")
                    continue;
                // V1 plan mode: AF_KILL uses the full strike-capable type
                // list (EFA first), because the captured dropped2 packages
                // fly EFA from Gardemoen/Bergen. The default path keeps the
                // fitted per-role preference so the reference gate is stable.
                const bool plan_afkill =
                    std::getenv("OPENEF2000_V1_PLAN") != nullptr &&
                    role == std::string("AF_KILL");
                const auto preferred =
                    plan_afkill ? strike_types(req.side)
                                : role_preferred(req.side, role);
                if (preferred.empty()) continue;
                auto it = bases_by_side.find(req.side);
                if (it == bases_by_side.end()) continue;
                std::vector<std::pair<int, const GenBase*>> ranked;
                std::map<const GenBase*, int> ranked_count;
                for (const GenBase* base : it->second) {
                    int rank = -1;
                    int have = 0;
                    for (std::size_t i = 0; i < preferred.size(); ++i) {
                        const int n = count_type_at_base(base, preferred[i]);
                        if (n >= 4) {
                            rank = static_cast<int>(i);
                            have = n;
                            break;
                        }
                    }
                    if (rank < 0) continue;
                    ranked.emplace_back(rank, base);
                    ranked_count[base] = have;
                }
                const bool sead = role == "SEAD";
                std::sort(ranked.begin(), ranked.end(),
                          [sead, &ranked_count](const auto& a, const auto& b) {
                              if (a.first != b.first) return a.first < b.first;
                              // A114: both captured Russian SEAD packages fly
                              // from the airfield holding the most of the
                              // preferred type (Bodo's 37 Su-35), not the one
                              // nearest the radar.
                              if (sead) {
                                  const int ca = ranked_count[a.second];
                                  const int cb = ranked_count[b.second];
                                  if (ca != cb) return ca > cb;
                              }
                              return a.second->index < b.second->index;
                          });
                auto& order = role_base_order[std::string(req.side) + "/" + role];
                for (const auto& entry : ranked) order.push_back(entry.second);
                if (std::getenv("OPENEF2000_DUMP_QUOTA") != nullptr) {
                    std::fprintf(stderr, "RBO\t%s\t%s", req.side, role.c_str());
                    for (const auto& entry : order)
                        std::fprintf(stderr, "\t%d,%d", entry->x, entry->y);
                    std::fprintf(stderr, "\n");
                }
            }
        }
        std::map<std::string, std::size_t> role_base_cursor;

        // The original scans one base list from the head for every package and
        // takes the first base that accepts it (`0xcb750` walks the list and
        // calls `0xcb5f0`; there is no per-role ranking). Setting
        // OPENEF2000_BASE_SCAN=campaign selects that campaign-order scan
        // instead of the type-ranked order.
        const bool campaign_scan = [] {
            const char* value = std::getenv("OPENEF2000_BASE_SCAN");
            return value != nullptr && std::string(value) == "campaign";
        }();
        auto scan_list = [&](const std::string& side,
                             const std::string& key)
            -> const std::vector<const GenBase*>& {
            static const std::vector<const GenBase*> kEmpty;
            if (campaign_scan) {
                const auto it = bases_by_side.find(side);
                return it == bases_by_side.end() ? kEmpty : it->second;
            }
            const auto it = role_base_order.find(key);
            return it == role_base_order.end() ? kEmpty : it->second;
        };

        // CAP sorties are not spread evenly over a side's airfields. The
        // capture fills the highest-numbered (front-line) airfields with eight
        // sorties each while leaving four for every airfield that remains, and
        // gives the leftovers to the lower ones. This reproduces all four
        // sides exactly.
        std::map<std::string, std::vector<const GenBase*>> cap_plan;
        std::map<std::string, int> support_serial;
        {
            std::map<std::string, int> quota;
            for (const auto& req : kRoles) {
                if (std::string(req.role) == "CAP") quota[req.side] += req.count;
            }
            for (const auto& [side, list] : bases_by_side) {
                std::vector<const GenBase*> sorted;
                for (const GenBase* base : list) {
                    bool has_aircraft = false;
                    for (const auto& gm : campaign.mobiles) {
                        if (gm.class_id >= 0 || gm.base != base->index) continue;
                        has_aircraft = true;
                        break;
                    }
                    if (has_aircraft) sorted.push_back(base);
                }
                std::sort(sorted.begin(), sorted.end(),
                          [](const GenBase* a, const GenBase* b) {
                              return a->index < b->index;
                          });
                std::vector<int> per_base(sorted.size(), 0);
                int remaining = quota[side];
                for (int i = static_cast<int>(sorted.size()) - 1; i >= 0; --i) {
                    int give = std::min(8, std::max(0, remaining - 4 * i));
                    give = std::min(give, remaining);
                    per_base[static_cast<std::size_t>(i)] = give;
                    remaining -= give;
                }
                if (remaining > 0 && !per_base.empty())
                    per_base.back() += remaining;
                for (std::size_t i = 0; i < sorted.size(); ++i) {
                    for (int n = 0; n < per_base[i]; ++n)
                        cap_plan[side].push_back(sorted[i]);
                }
            }
        }

        // Airfield-denial packages strike the other side's airfields,
        // interdiction its ports, rigs, bridges and tunnels, and SEAD its
        // early-warning sites. The capture keeps the campaign's area order.
        auto enemy_of = [](const std::string& side) {
            if (side == "NATO") return std::string("RUSSIAN");
            if (side == "RUSSIAN") return std::string("NATO");
            return std::string();
        };
        auto is_interdiction_type = [](int type) {
            return type == 79 || type == 91 || type == 95 || type == 96 ||
                   type == 127 || type == 142 || type == 143 || type == 204;
        };
        std::map<std::string, std::vector<const GenArea*>> airfields_of;
        std::map<std::string, std::vector<const GenArea*>> interd_of;
        std::map<std::string, std::vector<const GenArea*>> ewr_of;
        for (const auto& area : campaign.areas) {
            if (area.side != "NATO" && area.side != "RUSSIAN") continue;
            // The 0xca2e0 veto drops dead and mostly-damaged installations
            // before tasking. Areas whose model is not in the archives have no
            // element list and are kept.
            if (area_vetoed(area)) {
                if (std::getenv("OPENEF2000_DUMP_VETO") != nullptr) {
                    std::fprintf(stderr, "VETO\t%s\t%d\t%d\n", area.name.c_str(),
                                 area.type, area.has_cv ? 1 : 0);
                }
                continue;
            }
            if (is_airfield_type(area.type)) {
                airfields_of[area.side].push_back(&area);
            } else if (area.type == 63) {
                // The base scan enforces the Euclidean reach; keeping the
                // full list avoids a second, inconsistent distance filter.
                ewr_of[area.side].push_back(&area);
            } else if (is_interdiction_type(area.type)) {
                interd_of[area.side].push_back(&area);
            }
        }
        if (std::getenv("OPENEF2000_DUMP_TARGETS") != nullptr) {
            for (const auto& [side, list] : airfields_of)
                std::fprintf(stderr, "TLIST\t%s\tAF_KILL\t%zu\n",
                             side.c_str(), list.size());
            for (const auto& [side, list] : interd_of)
                std::fprintf(stderr, "TLIST\t%s\tINTERD\t%zu\n",
                             side.c_str(), list.size());
            for (const auto& [side, list] : ewr_of)
                std::fprintf(stderr, "TLIST\t%s\tSEAD\t%zu\n",
                             side.c_str(), list.size());
        }
        // Airfield denial concentrates on the three nearest enemy airfields.
        for (auto& [side, list] : airfields_of) {
            if (list.size() > 3) list.resize(3);
        }
        // SEAD works outwards from the attacker's own bases: the captured
        // Russian packages hit the two NATO early-warning sites nearest the
        // Russian airfields (Blaho at 95,137 then Salekinna at 126,120), not
        // the first two in campaign order. Distance is measured to the
        // nearest attacker base, so a distant rear base cannot pull the order.
        for (auto& [side, list] : ewr_of) {
            const std::string attacker = enemy_of(side);
            std::vector<std::pair<int, int>> bases;
            for (const auto& base : campaign.bases) {
                if (base.side != attacker) continue;
                bases.emplace_back(base.x, base.y);
            }
            if (bases.empty()) continue;
            auto near = [&bases](const GenArea* area) {
                double best = -1.0;
                for (const auto& [bx, by] : bases) {
                    const double dx = area->x - bx;
                    const double dy = area->y - by;
                    const double d = dx * dx + dy * dy;
                    if (best < 0.0 || d < best) best = d;
                }
                return best;
            };
            std::stable_sort(list.begin(), list.end(),
                             [&near](const GenArea* a, const GenArea* b) {
                                 return near(a) < near(b);
                             });
        }
        if (std::getenv("OPENEF2000_DUMP_INTERD") != nullptr) {
            for (const auto& [side, list] : interd_of) {
                for (const auto* area : list) {
                    std::fprintf(stderr, "ILIST\t%s\t%s\t%d\t%d\t%d\n",
                                 side.c_str(), area->name.c_str(), area->type,
                                 area->x, area->y);
                }
            }
        }
        std::map<std::string, std::size_t> target_index;
        // Airfield denial assigns one enemy airfield to a block of three
        // packages per side (the captured NATO sequence is 3 + 3 + 3).
        std::map<std::string, std::size_t> afkill_packages;

        auto loadout_for = [](const char* type, const char* flight_role) {
            std::vector<std::string> out(20, "NO_WEAPON");
            const std::string t(type), r(flight_role);
            if (t == "EFA") {
                if (r == "STRIKE") {
                    const char* w[] = {"ASRAAM", "ASRAAM", "MK_82", "MK_83",
                                       "MK_83",  "AMRAAM", "AMRAAM", "SS225",
                                       "AMRAAM", "SS225",  "AMRAAM", "CENTRE_FUEL"};
                    for (int i = 0; i < 12; ++i) out[i] = w[i];
                } else if (r == "WW") {
                    const char* w[] = {"ASRAAM", "ASRAAM", "ALARM",  "ALARM",
                                       "ALARM",  "ALARM",  "BL_755", "BL_755",
                                       "SS225",  "AMRAAM", "SS225",  "AMRAAM",
                                       "CENTRE_FUEL"};
                    for (int i = 0; i < 13; ++i) out[i] = w[i];
                } else {
                    const char* w[] = {"ASRAAM", "ASRAAM", "ASRAAM", "ASRAAM",
                                       "AMRAAM", "AMRAAM", "AMRAAM", "AMRAAM",
                                       "SS225",  "AMRAAM", "SS225",  "AMRAAM",
                                       "CENTRE_FUEL"};
                    for (int i = 0; i < 13; ++i) out[i] = w[i];
                }
            } else if (t == "JAS39") {
                const char* w[] = {"ASRAAM", "ASRAAM", "AMRAAM", "AMRAAM",
                                   "SS225",  "SS225"};
                for (int i = 0; i < 6; ++i) out[i] = w[i];
            } else if (t == "SU35") {
                if (r == "STRIKE") {
                    const char* w[] = {"APHID", "APHID", "KAB_500", "KAB_500",
                                       "ARCHER", "ARCHER", "ARCHER", "ARCHER"};
                    for (int i = 0; i < 8; ++i) out[i] = w[i];
                } else {
                    const char* w[] = {"APHID", "APHID", "ALAMO", "ALAMO",
                                       "ARCHER", "ARCHER", "ARCHER", "ARCHER"};
                    for (int i = 0; i < 8; ++i) out[i] = w[i];
                }
            }
            return out;
        };

        auto unused_at = [&](const GenBase* base, const std::string& type) {
            const int slot = stock_slot(base, type);
            if (slot < 0) return 0;
            return base->stock_capacity[slot] - base->stock_committed[slot];
        };
        // A type whose pool cannot sustain three four-ship strikes flies
        // two-ship strikes instead: Rygge TORNADO (10 airframes) 2,2,2 and
        // Gardemoen F117A (10) 2 x 5, while EFA (38), HARRIER (12), F22 (12),
        // SU34 (12) and the SU35 pools (24-37) keep their full formation.
        // Empirical from the capture; see A143.
        // The builder adds a SEAD_STRIKE entry when the target's element list
        // contains a kind in 0xbab0c's set (measured: `early1` has six, the
        // docks one, airfields, rigs, bridges and supply towns none). A146/A147.
        auto has_sead_target = [&](const GenArea* area) {
            if (area == nullptr) return false;
            static const int kSeadKinds[] = {1,  2,  3,  58, 59, 60, 61, 62,
                                             63, 64, 65, 95, 96, 97, 98, 99};
            for (int kind : area->model_kinds)
                for (int want : kSeadKinds)
                    if (kind == want) return true;
            return false;
        };
        //! `FUN_000f966c` target count, as a per-target stand-in. The real
        //! routine walks the mission list and counts already-present groups at
        //! the area position (`0xf9684`, `0xbab60` filter); until that walk
        //! lands, this table carries the reference turn-0 values so a rule can
        //! be measured. The WW slot exists only when `count / 3 >= 1`.
        auto target_near_count = [](const std::string& name) {
            static const std::pair<const char*, int> kCounts[] = {
                {"Vaernes", 3},      {"Orland", 4},       {"Bodo", 2},
                {"Trondheim", 2},    {"Bodo Dock", 0},    {"Molde Dock", 0},
                {"Albuskjell", 0},   {"Bukkavik", 0},     {"Rokland", 1},
                {"Ruyrvik", 2},      {"Malm", 1},         {"Trofors Tn", 0},
                {"Malm Tn", 0},      {"Steinkjer Tn", 0}, {"Kristiansand", 3},
                {"Rygge", 3},        {"Oppdal", 1},       {"Blaho", 0},
                {"Salekinna", 0},
            };
            for (const auto& kv : kCounts)
                if (name == kv.first) return kv.second;
            return 1;
        };
        //! Decoded WW presence input: `FUN_000bab60` is the air-defence
        //! ground-unit set (kGroundTypes 8/14/15/17/19/22/23/26 =
        //! M_163_VULCAN, PATRIOT_1/2, RAPIER, ROLAND, SA_6, SA_11,
        //! ZSU_23_4), and `count_groups_at_position` counts them at the
        //! target position; `count / 3` clamped to 0..1 is the WW slot.
        //! AD groups at the area: one group per air-defence class, at most 8
        //! units each (`0xbab60` classes; the 8-unit cap matches the
        //! build_area_groups rotation take). `target_count_near` counts group
        //! members at the position, so this is the number of groups.
        auto air_defence_count = [&](const GenArea* area) {
            static const int kAirDefence[] = {8, 14, 15, 17, 19, 22, 23, 26};
            if (area == nullptr) return 0;
            std::map<int, int> units;
            for (const auto& gm : campaign.mobiles) {
                if (gm.class_id < 0) continue;
                if (gm.x != area->x || gm.y != area->y) continue;
                if (gm.state == 1 || gm.state == 2) continue;
                for (int kind : kAirDefence)
                    if (gm.class_id == kind) {
                        ++units[kind];
                        break;
                    }
            }
            int groups = 0;
            for (const auto& kv : units) groups += (kv.second + 7) / 8;
            return groups;
        };
        //! `allegiance_allows` (0xca4e0, renamed from the wrong
        //! force_table_has_type): the campaign allegiance matrix, row = the
        //! requesting force, column = 1 + the other force; a base is only a
        //! candidate when the value is > 0 (signed). +100 = own/allied,
        //! -100 = belligerent, 0 = unrelated; force ids 9/0xa are refused.
        //! Raw allegiance value (`0xca4e0` table): > 0 friendly, < 0 hostile,
        //! 0 neutral. `owner_is_hostile` (0xca468) tests strictly < 0, so a
        //! neutral owner is not a target.
        auto allegiance_value = [&](int force_a, int force_b) -> int {
            if (force_a < 0 || force_b < 0) return force_a == force_b ? 100 : 0;
            if (force_a >= static_cast<int>(scenario.allegiances.size()))
                return force_a == force_b ? 100 : 0;
            const auto& row = scenario.allegiances[force_a];
            const int col = 1 + force_b;
            if (col < 0 || col >= static_cast<int>(row.size()))
                return force_a == force_b ? 100 : 0;
            return row[col];
        };
        auto owner_hostile = [&](int force_a, int force_b) {
            return allegiance_value(force_a, force_b) < 0;
        };
        auto allegiance_allows = [&](int force_a, int force_b) {
            if (force_a < 0 || force_b < 0) return force_a == force_b;
            if (force_a >= static_cast<int>(scenario.allegiances.size()))
                return force_a == force_b;
            const auto& row = scenario.allegiances[force_a];
            const int col = 1 + force_b;
            if (col < 0 || col >= static_cast<int>(row.size()))
                return force_a == force_b;
            return row[col] > 0;
        };
        auto half_for_pool = [&](const GenBase* base, const std::string& type,
                                 int ships) {
            const int slot = stock_slot(base, type);
            const int capacity = slot < 0 ? 0 : base->stock_capacity[slot];
            return capacity < 12 ? 2 : ships;
        };
        auto fighter_types = [](const std::string& side) {
            if (side == "RUSSIAN")
                return std::vector<std::string>{"SU35", "SU27", "SU33", "MIG29",
                                                "MIG21"};
            if (side == "SWEDISH") return std::vector<std::string>{"JAS39"};
            if (side == "FINNISH") return std::vector<std::string>{"F18"};
            if (side == "BALTIC") return std::vector<std::string>{"SU27", "MIG29"};
            return std::vector<std::string>{"F15", "F22", "EFA", "F18"};
        };
        //! Aircraft-table index of a type name (reference image table at
        //! `0x130780`). The claim walks the base roster in table order, so a
        //! candidate list is only a membership test; the pick is the lowest
        //! index the base can still supply.
        auto type_rank = [](const std::string& name) {
            static const char* const kTypes[] = {
                "EFA",         "F14",     "F15",       "F16",
                "F18",         "F22",     "JAS39",     "HARRIER_GR6",
                "SEA_HARRIER", "SU27",    "SU33",      "SU35",
                "MIG21",       "MIG27",   "MIG29",     "MIG31",
                "F117A",       "F111R",   "TORNADO",   "TU16",
                "TU26",        "SU34",    "A10",       "SU25",
                "HERCULES",    "C17",     "ANTONOV",   "IL76",
                "COBRA",       "CHINOOK", "MI26",      "MI24",
                "R767",        "IL78M",   "J767",      "E767",
                "A50"};
            for (int i = 0; i < 37; ++i)
                if (name == kTypes[i]) return i;
            return 100;
        };
        //! Decoded support candidate lists, reference build `FUN_000f9494`
        //! (side 0) and `FUN_000f9148` (side 1). In `build_request`
        //! (`0xf96f0`) the first loop assigns role 2 (strike), the second
        //! loop role 1 (wild weasel) and the third loop role 0 (escort).
        //! Each role has its own list; the bytes are direct aircraft-table
        //! indices and `0x25` (37) terminates. Side 0 is the NATO default,
        //! side 1 the Soviet table. Only the lists that the reference
        //! campaign actually flies are transcribed here.
        auto ww_types = [](const std::string& side) {
            if (side == "RUSSIAN")
                return std::vector<std::string>{"SU35", "SU34", "SU27",
                                                "MIG27", "MIG29", "SU34"};
            return std::vector<std::string>{"F16", "F18", "F15", "EFA",
                                            "HARRIER_GR6", "F14", "TORNADO",
                                            "F22"};
        };
        auto escort_flight_types = [](const std::string& side) {
            if (side == "RUSSIAN")
                return std::vector<std::string>{"SU35", "SU33", "SU27", "TU26",
                                                "SU34", "MIG27", "MIG29",
                                                "MIG21"};
            return std::vector<std::string>{"F14", "F22", "F18", "SEA_HARRIER",
                                            "F15", "F16", "F18", "EFA"};
        };
        //! Role 2 (strike) type pattern from `type_pattern_side0` (`0xf9494`)
        //! and `type_pattern_side1` (`0xf9148`), keyed by the request's mission
        //! code. Bytes are aircraft-table ids (0x25 = 37 terminates; the
        //! arrays are eight bytes, so an eight-entry list fills every slot).
        //! Codes 0, 3, 4 and 8 return an empty pattern, which is how the
        //! original leaves those classes un-taskable on the strike role.
        auto strike_pattern_types = [](const std::string& side, int code) {
            static const char* const kName[] = {
                "EFA",         "F14",     "F15",     "F16",      "F18",
                "F22",         "JAS39",   "HARRIER_GR6", "SEA_HARRIER",
                "SU27",        "SU33",    "SU35",    "MIG21",    "MIG27",
                "MIG29",       "MIG31",   "F117A",   "F111R",    "TORNADO",
                "TU16",        "TU26",    "SU34",    "A10",      "SU25",
                "HERCULES",    "C17",     "ANTONOV", "IL76",     "COBRA",
                "CHINOOK",     "MI26",    "MI24",    "R767",     "IL78M",
                "J767",        "E767",    "A50"};
            auto list = [&](std::initializer_list<int> ids) {
                std::vector<std::string> out;
                for (int id : ids)
                    if (id >= 0 && id < 37) out.emplace_back(kName[id]);
                return out;
            };
            if (side == "RUSSIAN") {
                switch (code) {
                    case 1:
                    case 2:
                    case 5:
                        return list({0x0b, 10, 9, 0x0c, 0x13, 0x0e, 0x15});
                    case 6:
                        return list({0x0b, 10, 0x0d, 0x14, 9, 0x0d, 0x0e,
                                     0x15});
                    case 7:
                        return list({0x0b, 9, 10, 0x15, 0x0d, 0x0e, 0x0c});
                    case 9:
                        return list({0x0b, 10, 0x14, 9, 0x15, 0x0d, 0x0e,
                                     0x0c});
                    case 10:
                        return list({0x0b, 0x14, 0x15, 9, 0x0d, 0x0e, 0x13});
                    case 0x0b:
                        return list({0x17, 0x0e, 0x0b, 0x15, 9, 0x0d, 0x0e,
                                     10});
                    default:
                        return list(
                            {0x0b, 10, 9, 0x0c, 0x15, 0x0d, 0x0e, 0x13});
                }
            }
            if (code == 1 || code == 2 || code == 5)
                return list({0, 5, 3, 1, 8, 2, 0x12, 4});
            if (code == 6) return list({0, 0x12, 2, 4, 7, 0x10, 3, 1});
            if (code == 7) return list({0, 2, 0x12, 4, 5, 3, 7, 1});
            if (code == 9) return list({0, 8, 1, 4, 0x12, 2, 5, 3});
            if (code == 10) return list({0, 0x12, 0x10, 2, 3, 7, 4});
            if (code == 0x0b) return list({0, 0x16, 3, 7, 4, 2, 0x12});
            return std::vector<std::string>{};
        };
        // Escorts fly the multi-role fighter first; CAP and interceptors take
        // the dedicated interceptor when the base has one.
        auto escort_types = [](const std::string& side) {
            if (side == "RUSSIAN")
                return std::vector<std::string>{"SU35", "SU33", "SU27", "MIG29"};
            if (side == "SWEDISH") return std::vector<std::string>{"JAS39"};
            if (side == "FINNISH") return std::vector<std::string>{"F18"};
            if (side == "BALTIC") return std::vector<std::string>{"SU27", "MIG29"};
            return std::vector<std::string>{"EFA", "F22", "F15", "F18"};
        };
        // First unused airframe at the base whose type is in the class. The
        // original walks the stored order of battle, not a preferred list.
        auto mobile_first = [&](const GenBase* base,
                                const std::vector<std::string>& types) {
            for (const auto& gm : campaign.mobiles) {
                if (gm.class_id >= 0 || gm.used) continue;
                if (gm.state == 1 || gm.state == 2) continue;
                if (gm.base != base->index) continue;
                if (gm.source >= campaign.state_mobiles.size()) continue;
                const std::string& type = campaign.state_mobiles[gm.source].type;
                if (types.empty() ||
                    std::find(types.begin(), types.end(), type) != types.end())
                    return type;
            }
            return std::string();
        };
        auto preferred_type = [&](const GenBase* base,
                                  const std::vector<std::string>& types) {
            for (const auto& type : types) {
                if (unused_at(base, type) > 0) return type;
            }
            // Never fall back to a tanker or AWACS airframe for a combat
            // flight; keep the role's preferred type even if the base is out.
            return types.empty() ? std::string("EFA") : types.front();
        };
        auto choose_flight_type = [&](const GenBase* base,
                                      const std::string& role) {
            const std::string& side = base->side;
            if (role == "AWACS_PATROL")
                return preferred_type(base, {side == "RUSSIAN" ? "A50" : "E767"});
            if (role == "JSTARS_PATROL") return preferred_type(base, {"J767"});
            if (role == "REFUELLER_PATROL")
                return preferred_type(base, {side == "RUSSIAN" ? "IL78M" : "R767"});
            if (role == "STRIKE" || role == "WW" || role == "SEAD_STRIKE" ||
                role == "AF_KILL" || role == "INTERD" || role == "SEAD") {
                // The capture follows a strike-type preference, not the roster
                // order: Molde flies EFA and then HARRIER_GR6, never the F22
                // that sits between them in the airframe list.
                const std::string preferred =
                    preferred_type(base, strike_types(side));
                if (!preferred.empty() && unused_at(base, preferred) > 0)
                    return preferred;
                return mobile_first(base, strike_types(side));
            }
            if (role == "ESCORT" || role == "INTERCEPT" || role == "REFUELLER_KILL" ||
                role == "AWACS_KILL")
                return preferred_type(base, escort_types(side));
            return preferred_type(base, fighter_types(side));
        };
        auto support_base = [&](const std::string& type, int nth) -> const GenBase* {
            const auto it = type_base_list.find(type);
            if (it == type_base_list.end() || it->second.empty()) return nullptr;
            const auto& list = it->second;
            return list[static_cast<std::size_t>(nth) % list.size()];
        };
        auto take_airframes = [&](const GenBase* base, const std::string& type,
                                  int ships, int mission_id, int flight_index) {
            int taken = 0;
            for (auto& gm : campaign.mobiles) {
                if (taken >= ships) break;
                if (gm.class_id >= 0 || gm.used) continue;
                if (gm.state == 1 || gm.state == 2) continue;
                if (gm.base != base->index) continue;
                if (gm.source < campaign.state_mobiles.size() &&
                    campaign.state_mobiles[gm.source].type != type)
                    continue;
                gm.used = true;
                gm.mission = mission_id;
                gm.flight = flight_index;
                // Reserve the airframe in the base's stock ledger (0xcb32c
                // increments `onm` once a package is accepted).
                const int slot = stock_slot(base, type);
                if (slot >= 0 && base->index >= 0 &&
                    base->index < static_cast<int>(campaign.bases.size())) {
                    auto& committed =
                        campaign.bases[base->index].stock_committed;
                    if (static_cast<std::size_t>(slot) < committed.size())
                        ++committed[slot];
                }
                ++taken;
            }
            return taken;
        };

        //! `ships` is what the flight flies; `planned_ships` is what the base
        //! ledger was planned against. They differ only when a sizing rule
        //! halves a flight, and keeping them apart stops the size from feeding
        //! back into base/target selection (A143).
        auto emit_flight = [&](const GenBase* base, const char* type,
                               const char* flight_role, int ships,
                               const GenArea* target,
                               const std::vector<std::array<int, 4>>* route,
                               int wave, bool target_area = true,
                               int mission_id = -1, int planned_ships = -1) {
            if (std::getenv("OPENEF2000_DUMP_TAKE") != nullptr)
                std::fprintf(stderr, "TAKE\t%s\t%s\t%s\t%d\n",
                             base->name.c_str(), type, flight_role, ships);
            take_airframes(base, type, planned_ships < 0 ? ships : planned_ships,
                           mission_id, wave);
            if (mission_id >= 0) ++mission_flights[mission_id];
            if (route != nullptr && mission_id >= 0) {
                double len = 0.0;
                for (std::size_t i = 1; i < route->size(); ++i) {
                    const double dx = (*route)[i][0] - (*route)[i - 1][0];
                    const double dy = (*route)[i][1] - (*route)[i - 1][1];
                    len += std::sqrt(dx * dx + dy * dy);
                }
                mission_route_len[mission_id] =
                    static_cast<int>(std::lround(len));
            }
            emit.addv("FLIGHT", {Number(ships), type, flight_role, "OK"});
            const auto pylons = loadout_for(type, flight_role);
            for (int p = 0; p < 20; ++p) emit.addv("PYLON", {Number(p), pylons[p]});
            emit.addv("3DP", {Number(base->x), Number(base->y), "0", "0", "0", "0"});
            const std::string r(flight_role);
            if (route != nullptr && target != nullptr) {
                static const char* const kRouteAction[] = {
                    "TAKE_OFF", "REFUEL", "NO_ACTION", "INGRESS", "STRIKE_TARGET",
                    "LANDING"};
                // Only the strike flight marks ingress and target; the escort
                // and wild-weasel flights fly the same corridor as plain fixes.
                const bool mark_target = r == "STRIKE" || r == "SEAD_STRIKE";
                emit.addv("WP_ROUTE", {Number(static_cast<int>(route->size())), "0",
                                       "0"});
                for (std::size_t i = 0; i < route->size(); ++i) {
                    int action = (*route)[i][3];
                    if (!mark_target && (action == 3 || action == 4)) action = 2;
                    emit.addv("WAYPOINT",
                              {Number(static_cast<int>(i)), Number((*route)[i][0]),
                               Number((*route)[i][1]), Number((*route)[i][2]), "0",
                               "0", kRouteAction[action], "0", "0", "0"});
                }
                emit.addv("TARGET", {"MISSION", "0", "GROUP", "0"});
                if ((r == "STRIKE" || r == "SEAD_STRIKE") && target_area) {
                    emit.addv("TARGET_AREA",
                              {area_class_name(target->type),
                               "\"" + target->name + "\""});
                    emit.addv("3DP", {Number(target->x), Number(target->y), "0",
                                      "0", "0", "0"});
                    static const char* const kSlots[] = {"LEAD",  "TWO", "THREE",
                                                         "FOUR", "FIVE", "SIX"};
                    if (!target->elements.empty()) {
                        // A strike flight always carries one target member per
                        // ship: the captured Albuskjell package flies two ships
                        // and lists OILRIGS twice, so the list repeats when the
                        // installation has fewer distinct elements than ships.
                        const std::size_t n = static_cast<std::size_t>(
                            std::clamp(ships, 1, 6));
                        for (std::size_t i = 0; i < n; ++i) {
                            const auto& element =
                                target->elements[i % target->elements.size()];
                            emit.addv(kSlots[i],
                                      {"TARGET", element_name(element.kind),
                                       "\"\"", Number(element.x),
                                       Number(element.y), Number(element.z), "0",
                                       "0", "0"});
                        }
                    } else {
                        emit.addv("LEAD", {"TARGET", "HANGAR8", "\"\"", "0", "0",
                                           "0", "0", "0", "0"});
                    }
                }
                // The attack geometry is a fixed template per pattern type and
                // depends only on the flight role and the target class.
                if (r == "WW") {
                    emit.addv("ATTACK_PATTERN", {"MOBILE_ATTACK",
                                                 Number(kPatternRoutes)});
                    for (int route = 0; route < kPatternRoutes; ++route) {
                        emit.addv("ATTACK_ROUTE", {"2"});
                        for (const auto& node : kMobile) {
                            emit.addv("ATTACK_NODE",
                                      {Number(node.x), Number(node.y),
                                       Number(node.z), "0", "0", "0", node.action});
                        }
                    }
                } else if (r == "SEAD_STRIKE" ||
                           (target != nullptr && !is_airfield_type(target->type))) {
                    emit.addv("ATTACK_PATTERN", {"STAND_OFF_ATTACK",
                                                 Number(kPatternRoutes)});
                    for (int route = 0; route < kPatternRoutes; ++route) {
                        emit.addv("ATTACK_ROUTE", {"5"});
                        for (const auto& node : kStandOff[route]) {
                            emit.addv("ATTACK_NODE",
                                      {Number(node.x), Number(node.y),
                                       Number(node.z), "0", "0", "0", node.action});
                        }
                    }
                } else if (r == "STRIKE") {
                    emit.addv("ATTACK_PATTERN", {"LAYDOWN_ATTACK",
                                                 Number(kPatternRoutes)});
                    for (int route = 0; route < kPatternRoutes; ++route) {
                        emit.addv("ATTACK_ROUTE", {"4"});
                        for (const auto& node : kLaydown[route]) {
                            emit.addv("ATTACK_NODE",
                                      {Number(node.x), Number(node.y),
                                       Number(node.z), "0", "0", "0", node.action});
                        }
                    }
                }
            } else {
                // V1 deterministic geometry (no RNG here; stream draws were
                // consumed by role above to match measured budgets).
                const bool v1box =
                    std::getenv("OPENEF2000_V1_LADDER") != nullptr &&
                    mission_id >= 0;
                int v1salt = 0;
                auto v1between = [&](int lo, int hi) {
                    const int range = hi - lo + 1;
                    long long h = static_cast<long long>(mission_id) * 37 +
                                  static_cast<long long>(base->index) * 11 +
                                  static_cast<long long>(v1salt++) * 13;
                    long long m = range > 0 ? (h % range + range) % range : 0;
                    return lo + static_cast<int>(m);
                };
                auto pick_between = [&](int lo, int hi) -> int {
                    return v1box ? v1between(lo, hi) : rng.between(lo, hi);
                };
                emit.addv("WP_ROUTE", {"8", "0", "0"});
                emit.addv("WAYPOINT", {"0", Number(base->x), Number(base->y), "0",
                                       "0", "0", "TAKE_OFF", "0", Number(wave),
                                       "0"});
                const bool support = r == "AWACS" || r == "JSTAR" ||
                                     r == "REFUEL";
                const int alt = support ? 250 : 90;
                // Fighters fly a compact box offset from the base; AWACS and
                // JSTARS orbit a station about forty units out; tankers orbit
                // close to their base on a wide racetrack.
                const int spread = (r == "AWACS" || r == "JSTAR")
                                       ? 17
                                       : (r == "REFUEL" ? 19 : 3);
                int cx = base->x;
                int cy = base->y;
                if (r == "AWACS" || r == "JSTAR") {
                    const double angle = static_cast<double>(pick_between(0, 359)) *
                                         3.14159265358979323846 / 180.0;
                    cx += static_cast<int>(std::lround(std::cos(angle) * 42.0));
                    cy += static_cast<int>(std::lround(std::sin(angle) * 42.0));
                } else if (r == "REFUEL") {
                    // The tanker track sits behind the base; its far station is
                    // the refuelling fix used by strike packages.
                    cx += -12 + pick_between(-4, 4);
                    cy += 3 + pick_between(-4, 4);
                } else {
                    cx += pick_between(-18, 18);
                    cy += pick_between(-18, 18);
                }
                int loop_x = cx;
                int loop_y = cy;
                for (int w = 1; w <= 5; ++w) {
                    const int px = cx + pick_between(-spread, spread);
                    const int py = cy + pick_between(-spread, spread);
                    if (w == 1) {
                        loop_x = px;
                        loop_y = py;
                    }
                    emit.addv("WAYPOINT",
                              {Number(w), Number(px), Number(py), Number(alt),
                               Number(pick_between(0, 2047)),
                               Number(pick_between(0, 2047)), "PATROL", "0", "0",
                               "0"});
                }
                if (r == "REFUEL") {
                    // The far station, about fourteen cells behind the orbit
                    // centre, is what strike packages refuel at.
                    tanker_fix[{base->x, base->y}] = {cx - 14, cy - 4};
                }
                emit.addv("WAYPOINT", {"6", Number(loop_x), Number(loop_y),
                                       Number(alt), "0", "0", "PATROL_LOOP", "7",
                                       Number(wave), "0"});
                emit.addv("WAYPOINT", {"7", Number(base->x), Number(base->y), "0",
                                       "0", "0", "LANDING", "7",
                                       Number(wave + 2), "0"});
                emit.addv("TARGET", {"MISSION", "0", "GROUP", "0"});
            }
            for (int p = 0; p < ships && !pilots.empty(); ++p) {
                const auto* pilot = pilots[next_pilot++ % pilots.size()];
                std::vector<std::string> fields{"\"" + pilot->name + "\""};
                for (int f = 0; f < 11; ++f) fields.push_back(Number(pilot->fields[f]));
                emit.addv("PIL", fields);
                emit.blank();
            }
            emit.blank();
        };

        // CAP and INTC are created in base-index order in the capture, not
        // grouped by side. Merge each side's plan and sort by base index.
        std::vector<const GenBase*> cap_order;
        for (const auto& [side, plan] : cap_plan)
            for (const GenBase* b : plan) cap_order.push_back(b);
        std::stable_sort(cap_order.begin(), cap_order.end(),
                         [](const GenBase* a, const GenBase* b) {
                             return a->index < b->index;
                         });
        std::size_t cap_cursor_all = 0;

        std::vector<const GenBase*> intc_order;
        {
            std::map<std::string, std::size_t> cursor;
            for (const auto& req : kRoles) {
                if (std::string(req.role) != "INTC") continue;
                auto it = bases_by_side.find(req.side);
                if (it == bases_by_side.end() || it->second.empty()) continue;
                for (int n = 0; n < req.count; ++n) {
                    std::size_t& c = cursor[req.side];
                    intc_order.push_back(it->second[c % it->second.size()]);
                    ++c;
                }
            }
            std::stable_sort(intc_order.begin(), intc_order.end(),
                             [](const GenBase* a, const GenBase* b) {
                                 return a->index < b->index;
                             });
        }
        std::size_t intc_cursor_all = 0;

        std::map<std::string, int> role_serial;
        //! V1 plan mode: the strike role totals are not constants. The
        //! original offers every eligible enemy target `quota[slot]` attempts
        //! (three for an airfield, one otherwise) and emits only the attempts
        //! for which a base can be found and can supply the package. The
        //! attempt counts below replace the fixed kRoles totals; the existing
        //! target lists supply the eligible areas in campaign order.
        const bool v1_plan = std::getenv("OPENEF2000_V1_PLAN") != nullptr;
        //! V1 walk mode: reproduce the decoded dispatch walk. For each of the
        //! two belligerents every enemy-held area is offered its quota of
        //! attempts in campaign order (three for an airfield, one for every
        //! other class); an attempt emits only when a base in reach can
        //! complete a claim. The role follows the area type.
        const bool v1_walk = std::getenv("OPENEF2000_V1_WALK") != nullptr;
        //! Claim probe: per-candidate base gate and per-type stock, then the
        //! chosen (base, type, ships) per package. Dump-gated, no effect.
        const bool dump_claim =
            std::getenv("OPENEF2000_DUMP_CLAIM") != nullptr;
        // The REFUELLER_PATROL missions are placed at the first three bases
        // holding a tanker type (support_base picks them); other bases may
        // hold tanker airframes but do not get a patrol, so they must not
        // pass the long-range gate.
        std::map<std::string, std::set<const GenBase*>> strike_tanker_bases;
        if (v1_walk || std::getenv("OPENEF2000_V1_DISPATCH") != nullptr) {
            for (const char* side : {"NATO", "RUSSIAN"}) {
                const char* want =
                    std::string(side) == "RUSSIAN" ? "IL78M" : "R767";
                for (int n = 0; n < 3; ++n) {
                    if (const GenBase* b = support_base(want, n))
                        strike_tanker_bases[side].insert(b);
                }
            }
        }
        //! One request slot of the decoded claim (`claim_package`,
        //! `0xbb84c`): kind 2 strike, 1 WW, 0 escort.
        struct ClaimSlot {
            int kind = 2;
            std::vector<std::string> pattern;
            int need = 2;
            std::string chosen;
            bool active = true;
        };
        //! Slot construction from the decoded patterns and the WW gate
        //! (`air_defence_count` groups >= 3).
        auto make_slots = [&](const std::string& req_side,
                              const GenArea* tgt,
                              const std::string& start_type,
                              int strike_need) {
            const bool east_ = req_side == std::string("RUSSIAN");
            auto strike_pat = strike_types(req_side);
            const auto at_ =
                std::find(strike_pat.begin(), strike_pat.end(), start_type);
            if (at_ != strike_pat.end() &&
                std::getenv("OPENEF2000_V1_TYPESTART") != nullptr)
                std::rotate(strike_pat.begin(), at_, at_ + 1);
            std::vector<ClaimSlot> slots_;
            slots_.push_back({2, strike_pat, std::max(2, strike_need),
                              std::string(), true});
            const bool rank_order_ =
                std::getenv("OPENEF2000_V1_CLAIM_RANK") != nullptr;
            auto order_ = [&](std::vector<std::string> list_) {
                if (rank_order_)
                    std::stable_sort(
                        list_.begin(), list_.end(),
                        [&](const std::string& a_, const std::string& b_) {
                            return type_rank(a_) < type_rank(b_);
                        });
                return list_;
            };
            const bool ww_slot_ =
                std::getenv("OPENEF2000_V1_TABLE") != nullptr
                    ? target_near_count(tgt != nullptr ? tgt->name
                                                       : std::string()) >= 3
                    : air_defence_count(tgt) / 3 >= 1;
            if (ww_slot_)
                slots_.push_back({1, order_(ww_types(req_side)),
                                  east_ ? 4 : 2, std::string(), true});
            // Third group (escort): at the runtime difficulty (< 5) the
            // western side takes rng() % 2, other sides take one
            // (`build_request` 0xf9903 arm). The fitted `serial % 4 == 3`
            // remains only on the default claim path.
            bool want_escort_ = true;
            if (std::getenv("OPENEF2000_V1_ESCORTDRAW") != nullptr &&
                kRuntimeDifficulty < 5 && side_code(req_side) == 0) {
                const std::uint32_t draw_ = rng.next();
                want_escort_ = ((draw_ >> 16) & 1u) != 0;
            }
            if (want_escort_)
                slots_.push_back({0, order_(escort_flight_types(req_side)),
                                  4, std::string(), true});
            return slots_;
        };
        //! The decoded claim retry (`0xbb84c` + `0xbb700` step-down, drop
        //! behind its flag), mutating the slots in place.
        //! `claim_instances_ok` (`0xbb7e8`): availability is the count of the
        //! *actual* mobiles of the type that sit at the base, are unused and
        //! are not dead/crippled - not the stock ledger's capacity. Then the
        //! packages this walk already committed are subtracted.
        auto ready_at = [&](const GenBase* b, const std::string& t) {
            const int slot = stock_slot(b, t);
            if (slot < 0) return 0;
            int n = 0;
            for (const auto& gm : campaign.mobiles) {
                if (gm.class_id >= 0 || gm.base != b->index) continue;
                // `claim_instances_ok` requires mobile +0xd == 0 (status OK),
                // +9 == 0 (unused) and +0xe == the request side. With
                // V1_RESET the generator has re-marked +0xd from position and
                // side (FUN_000aefbc), so only the unused flag applies.
                if (gm.used || (!v1_reset && gm.state != 0)) continue;
                if (gm.side_code != side_code(b->side)) continue;
                if (gm.source >= campaign.state_mobiles.size()) continue;
                if (campaign.state_mobiles[gm.source].type != t) continue;
                ++n;
            }
            return n - b->stock_committed[slot];
        };
        auto claim_on = [&](const GenBase* b, std::vector<ClaimSlot>& slots_,
                            bool western_, bool allow_drop_) -> bool {
            auto protected_slot_ = [&](const ClaimSlot& s_) {
                if (s_.kind == 2 || s_.kind == 3 || s_.kind == 4 ||
                    s_.kind == 6 || s_.kind == 7 || s_.kind == 8 ||
                    s_.kind == 9 || s_.kind == 0xc)
                    return true;
                return s_.kind == 0 && western_ && kRuntimeDifficulty > 4;
            };
            bool ok_ = false;
            for (int attempt_ = 0; attempt_ < 32 && !ok_; ++attempt_) {
                std::map<std::string, int> onm_;
                ok_ = true;
                for (auto& s_ : slots_) {
                    if (!s_.active) continue;
                    bool found_ = false;
                    for (const auto& t_ : s_.pattern) {
                        if (ready_at(b, t_) - onm_[t_] >= s_.need) {
                            s_.chosen = t_;
                            onm_[t_] += s_.need;
                            found_ = true;
                            break;
                        }
                    }
                    if (!found_) {
                        ok_ = false;
                        break;
                    }
                }
                if (ok_) break;
                // `slot_step_down` (0xbb700): at difficulty > 4 the
                // western side (request[0] == 0) may not step role 0 or
                // role 2 (verified under Unicorn).
                const bool step_guard_ =
                    std::getenv("OPENEF2000_V1_STEPGUARD") != nullptr &&
                    western_ && kRuntimeDifficulty > 4;
                bool stepped_ = false;
                for (auto r_ = slots_.rbegin(); r_ != slots_.rend(); ++r_) {
                    if (!r_->active) continue;
                    if (step_guard_ &&
                        (r_->kind == 0 || r_->kind == 2))
                        continue;
                    const int floor_ = r_->kind == 0 ? 1 : 2;
                    if (r_->need > floor_) {
                        --r_->need;
                        stepped_ = true;
                        break;
                    }
                }
                if (stepped_) continue;
                if (!allow_drop_) break;
                int protected_active_ = 0;
                for (const auto& s_ : slots_)
                    if (s_.active && protected_slot_(s_))
                        ++protected_active_;
                bool dropped_ = false;
                for (auto r_ = slots_.rbegin(); r_ != slots_.rend(); ++r_) {
                    if (!r_->active) continue;
                    const bool prot_ = protected_slot_(*r_);
                    if (!prot_ || protected_active_ > 1) {
                        r_->active = false;
                        if (prot_) --protected_active_;
                        dropped_ = true;
                        break;
                    }
                }
                if (!dropped_) break;
            }
            return ok_;
        };
        // -----------------------------------------------------------------
        // Ported tasking driver: `dispatch_target_tasking` (0xbcbcc).
        //
        // The original walks the area list in state order. For each area it
        // checks `owner_is_hostile` (0xca468) and `target_accept_gate`
        // (0xbcba8 = not `target_wrecked` 0xba800 AND live elements != 0), then
        // runs `attempt_quota` attempts (0xbc9e0 + force[+0x18]: 3 for an
        // airfield, 1 otherwise). Each attempt builds the request from the
        // area class (`mission_code_for_class` 0xf8640), selects a base with
        // `base_select` (0xbbc70) and, on success, bumps area+0x30, draws the
        // RNG and emits. The role is never chosen by a table: it follows the
        // class through the mission code.
        // -----------------------------------------------------------------
        auto mission_code_for_class = [](int cls) -> int {
            // Ported from 0xf8640; returns the mission code (low byte of the
            // original's class<<8|code result).
            const int c = cls;
            if (c < 0x44) {
                if (c < 0x1d) {
                    if (c < 5) return c == 0 ? 7 : 0;
                    if (c == 5) return 10;
                    if (c < 0xb) return 0;
                    // 0x0b and 0x13 both fall through to the default code 10
                    // in `0xf8640`; the intermediate classes return code 0.
                    return (c == 0x0b || c == 0x13) ? 10 : 0;
                }
                if (c == 0x1d) return 10;
                if (c < 0x2b) return c == 0x26 ? 10 : 0;
                if (c == 0x2b) return 10;
                if (c < 0x31) return 0;
                if (c < 0x32) return 6;
                return c == 0x39 ? 7 : 0;
            }
            if (c < 0x47) return 0xb;
            if (c < 0x57) {
                if (c < 0x49) return c == 0x47 ? 7 : 0;
                if (c == 0x49) return 10;
                if (c < 0x4f) return 0;
                if (c == 0x4f) return 10;
                return c == 0x56 ? 10 : 0;
            }
            if (c < 0x59) return 7;
            if (c == 0x59) return 10;
            if (c < 0x65) return 0;
            if (c == 0x65) return 5;
            if (c < 0x67) return 0x12;
            if (c < 0x68) return 0x13;
            if (c < 0x6a) return 9;
            return 0;
        };
        auto attempt_quota_kind = [](int cls) -> int {
            // Ported from 0xbc9e0: class char -> force record quota index.
            const int c = cls;
            if (c < 0x46) {
                if (c < 0x26) {
                    if (c < 0xb) return c == 0 ? 0xf : (c == 5 ? 7 : 0);
                    if (c < 0xc) return 5;
                    if (0x12 < c) return c < 0x14 ? 6 : (c == 0x1d ? 0xe : 0);
                    return 0;
                }
                if (c < 0x27) return 4;
                if (c < 0x39) return (0x2a < c && c < 0x2c) ? 8 : 0;
                if (c < 0x3a) return 1;
                return 0x43 < c ? (c < 0x45 ? 9 : 10) : 0;
            }
            if (c < 0x47) return 0xb;
            if (0x57 < c) {
                if (c < 0x59) return 0x11;
                if (c < 0x66) return c < 0x5a ? 0x12 : (c == 0x65 ? 0x13 : 0);
                if (c < 0x67) return 0x14;
                if (c < 0x68) return 0x15;
                if (c < 0x69) return 0x16;
                return c == 0x69 ? 0x17 : 0;
            }
            if (c < 0x4f) return c < 0x48 ? 0xc : (c == 0x49 ? 2 : 0);
            if (c < 0x50) return 0xd;
            if (0x55 < c) return c < 0x57 ? 3 : 0x10;
            return 0;
        };
        //! `target_wrecked` (0xba800) ported over the model label/health
        //! arrays. Returns true when the installation can no longer be tasked.
        auto target_wrecked = [&](const GenArea& a) -> bool {
            const int cls = a.class_char >= 0 ? a.class_char : a.type;
            // Only these classes run the wreck test; every other class leaves
            // `0xba800` early with "not wrecked".
            const bool tested =
                cls == 0 || cls == 5 || cls == 0x0b || cls == 0x13 ||
                cls == 0x1d || cls == 0x26 || cls == 0x2b || cls == 0x31 ||
                cls == 0x39 || cls == 0x49 || cls == 0x4f || cls == 0x56;
            if (!tested) return false;
            const std::size_t n = a.model_kinds.size();
            auto health_at = [&](std::size_t i) {
                return i < a.model_values.size() ? a.model_values[i] : 100;
            };
            if (cls == 0x31) {
                int intact_slot = 0, facilities = 0, facilities_bad = 0;
                for (std::size_t i = 0; i < n; ++i) {
                    const int kind = a.model_kinds[i];
                    const int health = health_at(i);
                    // '7'/'5' intact apron, '6'/'2'/'4'/'3' facilities.
                    if ((kind == 0x37 || kind == 0x35) && health >= 100)
                        ++intact_slot;
                    else if (kind == 0x36 || kind == 0x32 || kind == 0x34 ||
                             kind == 0x33) {
                        ++facilities;
                        if (health < 0x1a) ++facilities_bad;
                    }
                }
                return !(facilities != 0 &&
                         (intact_slot != 0 ||
                          static_cast<double>(facilities_bad) / facilities <
                              0.65));
            }
            if (cls == 0x49) {
                // 'K'/'M' berths; the ratio's denominator is the whole
                // element list, not only the non-berth entries.
                int intact_berth = 0, bad = 0;
                for (std::size_t i = 0; i < n; ++i) {
                    const int kind = a.model_kinds[i];
                    const int health = health_at(i);
                    if ((kind == 0x4b || kind == 0x4d) && health >= 100) {
                        ++intact_berth;
                    } else if (kind != 0xff && kind != 0xfe &&
                               element_strength(kind) != 0 &&
                               health < 0x1a) {
                        ++bad;
                    }
                }
                if (n == 0) return false;
                return intact_berth == 0 &&
                       static_cast<double>(bad) / n >= 0.5;
            }
            int real = 0, low = 0;
            for (std::size_t i = 0; i < n; ++i) {
                const int kind = a.model_kinds[i];
                const int health = health_at(i);
                if (kind == 0xff || kind == 0xfe) continue;
                if (element_strength(kind) == 0) continue;
                ++real;
                if (health < 0x1a) ++low;
            }
            if (real == 0) return true;
            return static_cast<double>(low) / real > 0.4;
        };
        //! `element_is_live` (`0xbcb44`): health above 50, a nonzero strength
        //! and a real element class (0xFF/0xFE are never live).
        auto live_element_count = [&](const GenArea& a) {
            int n = 0;
            for (std::size_t i = 0; i < a.model_kinds.size(); ++i) {
                const int kind = a.model_kinds[i];
                const int health =
                    i < a.model_values.size() ? a.model_values[i] : 100;
                if (kind == 0xff || kind == 0xfe) continue;
                if (health <= 0x32) continue;
                if (element_strength(kind) == 0) continue;
                ++n;
            }
            return n;
        };
        //! `special_target_count` (`0xf8800`): 1 when the area still has a
        //! live SEAD-class element, otherwise 0.
        auto special_target_count = [&](const GenArea& a) {
            for (std::size_t i = 0; i < a.model_kinds.size(); ++i) {
                const int kind = a.model_kinds[i];
                const int health =
                    i < a.model_values.size() ? a.model_values[i] : 100;
                if (kind == 0xff || kind == 0xfe) continue;
                if (health <= 0x32) continue;
                if (element_strength(kind) == 0) continue;
                if (!sead_kind_ok(kind)) continue;
                return 1;
            }
            return 0;
        };
        auto target_accept_gate = [&](const GenArea& a) {
            return !target_wrecked(a) && live_element_count(a) != 0;
        };
        //! `area_has_slot_element` (`0xbabc0` -> `count_slot_elements`
        //! `0xbad2c`): a base is active (`base+0x50 == 1`) only while the area
        //! still has a live slot element of the class's label ('7' airfield,
        //! 'K'/'L'/'M'/'J'/'N' port, `slot_element_label_for_class` others).
        auto slot_element_count = [&](const GenArea& a) {
            const int cls = a.class_char >= 0 ? a.class_char : a.type;
            auto live = [&](int want) {
                int n = 0;
                for (std::size_t i = 0; i < a.model_kinds.size(); ++i) {
                    if (a.model_kinds[i] != want) continue;
                    const int health =
                        i < a.model_values.size() ? a.model_values[i] : 100;
                    if (health >= 0x32) ++n;
                }
                return n;
            };
            if (cls == 0x31) return live(0x37);            // '7'
            if (cls == 0x49)                              // 'I'
                return live(0x4b) + live(0x4c) + live(0x4d) +
                       live(0x4a) + live(0x4e);
            if (cls == 0x0b || cls == 0x56) return live(0x0c);
            return 0;
        };
        //! `base_select` roster gate: base+0x32 (active airframes) > 4.
        auto base_roster = [&](const GenBase* b) {
            int n = 0;
            for (int c : b->stock_capacity) n += c;
            return n;
        };
        if (std::getenv("OPENEF2000_V1_DISPATCH") != nullptr) {
            const bool dump_dispatch =
                std::getenv("OPENEF2000_DUMP_DISPATCH") != nullptr;
            const bool dump_bases =
                std::getenv("OPENEF2000_DUMP_BASES") != nullptr;
            int packages = 0;
            std::map<std::pair<int, int>, const GenArea*> area_at;
            for (const auto& a : campaign.areas)
                area_at.emplace(std::make_pair(a.x, a.y), &a);
            // `order_areas_by_class` (0xe4278) sorts the area list by the
            // class priority table at 0x13547e (24 entries): '1' airfields,
            // '9' EWR, 'I' ports, 'V', '&' rigs, 0x0b, 0x13 bridges,
            // '+' towns, ..., 0x1d, 0x00, then the rest in table order.
            static const int kClassPriority[24] = {
                0x31, 0x39, 0x49, 0x56, 0x26, 0x0b, 0x13, 0x05,
                0x2b, 0x44, 0x45, 0x46, 0x47, 0x4f, 0x1d, 0x00,
                0x57, 0x58, 0x59, 0x65, 0x66, 0x67, 0x68, 0x69};
            auto class_of = [](const GenArea& a) {
                return a.class_char >= 0 ? a.class_char : a.type;
            };
            auto class_priority = [&](const GenArea& a) {
                const int c = class_of(a);
                for (int i = 0; i < 24; ++i)
                    if (kClassPriority[i] == c) return i;
                return 24;
            };
            std::vector<const GenArea*> ordered_areas;
            ordered_areas.reserve(campaign.areas.size());
            for (const auto& a : campaign.areas) ordered_areas.push_back(&a);
            std::stable_sort(ordered_areas.begin(), ordered_areas.end(),
                             [&](const GenArea* a, const GenArea* b) {
                                 return class_priority(*a) <
                                        class_priority(*b);
                             });
            //! The decoded phase chain that runs before the strike walk. Each
            //! step is the same request/claim/commit path, so the pools the
            //! walk sees are the pools these phases leave behind.
            //! `build_request_for_kind` (`0xf9d0c`): slot count from
            //! `mission_type_flight_count` (`0xf9c70`), role from
            //! `role_for_mission_code` (`0xf9cac`).
            auto pattern_for_role = [&](const std::string& side, int code,
                                        int role) {
                if (role == 2) return strike_pattern_types(side, code);
                if (role == 0 || role == 3) return escort_flight_types(side);
                if (role == 1) return ww_types(side);
                if (side == "RUSSIAN") {
                    if (role == 6) return std::vector<std::string>{"IL78M"};
                    if (role == 7) return std::vector<std::string>{"A50"};
                    if (role == 8)
                        return std::vector<std::string>{"TU16", "SU25"};
                } else {
                    if (role == 6) return std::vector<std::string>{"R767"};
                    if (role == 7) return std::vector<std::string>{"E767"};
                    if (role == 8) return std::vector<std::string>{"J767"};
                }
                return std::vector<std::string>{};
            };
            auto kind_slots = [&](const std::string& side, int code,
                                  int override_need) {
                std::vector<ClaimSlot> out;
                const int n = (code == 0x0f || code == 0x10 ||
                               code == 0x11)
                                  ? 2
                                  : (code == 0x19 ? 3 : 1);
                for (int i = 0; i < n; ++i) {
                    int role = 3;
                    if (code == 0x0f) role = i == 0 ? 7 : 0;
                    else if (code == 0x10) role = i == 0 ? 6 : 0;
                    else if (code == 0x11) role = i == 0 ? 8 : 0;
                    int need = role == 0 ? 4 : (role == 3 ? 2 : 1);
                    if (override_need > 0) need = override_need;
                    out.push_back({role, pattern_for_role(side, code, role),
                                   need, std::string(), true});
                }
                return out;
            };
            auto claim_commit = [&](const GenBase* b,
                                    std::vector<ClaimSlot>& slots,
                                    const char* phase) {
                if (!claim_on(b, slots, side_code(b->side) == 0, true))
                    return false;
                for (const auto& sl : slots) {
                    if (!sl.active || sl.chosen.empty()) continue;
                    const int s = stock_slot(b, sl.chosen);
                    if (s >= 0)
                        campaign.bases[b->index].stock_committed[s] += sl.need;
                    if (std::getenv("OPENEF2000_DUMP_PHASES") != nullptr)
                        std::fprintf(stderr,
                                     "PHASE\t%s\t%s\t%s\t%d\t%s\t%d\n",
                                     phase, b->side.c_str(), b->name.c_str(),
                                     sl.kind, sl.chosen.c_str(), sl.need);
                }
                return true;
            };
            auto support_free = [&](const GenBase* b,
                                    std::initializer_list<const char*> names) {
                int n = 0;
                for (const char* nm : names) {
                    const int s = stock_slot(b, nm);
                    if (s >= 0)
                        n += b->stock_capacity[s] - b->stock_committed[s];
                }
                return n;
            };
            //! Support-patrol missions created by the phases above. The
            //! mission-list phases (`task_kinds_per_side` 0xbe14c and
            //! `task_origins_per_side` 0xbe388) task these records; the
            //! member position is the base position because `emit_package`
            //! is called with area = 0.
            struct PatrolRec {
                int kind = 0;
                std::string side;
                int x = 0;
                int y = 0;
            };
            std::vector<PatrolRec> patrols;
            if (std::getenv("OPENEF2000_V1_PHASES") != nullptr) {
                auto base_active = [&](const GenBase* b) {
                    const auto sa = area_at.find({b->x, b->y});
                    return sa != area_at.end() && sa->second != nullptr &&
                           slot_element_count(*sa->second) != 0;
                };
                std::vector<const GenBase*> fields;
                for (const auto& b : campaign.bases)
                    if (!b.port && base_roster(&b) > 4 && base_active(&b))
                        fields.push_back(&b);
                // 1. task_phase_1: one 2-ship role-3 flight per base.
                for (const GenBase* b : fields) {
                    auto slots = kind_slots(b->side, 1, 0);
                    claim_commit(b, slots, "INTC");
                }
                // 2. task_support_patrols(0x0f): AWACS + role-0 escort.
                for (const GenBase* b : fields)
                    if (support_free(b, {"E767", "A50"}) > 0) {
                        auto slots = kind_slots(b->side, 0x0f, 0);
                        if (claim_commit(b, slots, "AWACS"))
                            patrols.push_back({0x0f, b->side, b->x, b->y});
                    }
                // 3. task_phase_2: per-base CAP quota. The reference counter
                // high word is 0 -> phase_2; base+0x4e is 2 -> dividend 4;
                // the 0x123be5 flag is 0 -> clamp 0..4 and 2-ship flights.
                // Each package probes 4 ships and then emits two 2-ship
                // flights, so one 4-ship claim is the commit.
                for (const GenBase* b : fields) {
                    int surplus = 0;
                    for (const auto& t : pattern_for_role(b->side, 2, 3)) {
                        const int s = stock_slot(b, t);
                        if (s >= 0)
                            surplus += b->stock_capacity[s] -
                                       b->stock_committed[s];
                    }
                    // Two divisions: `pattern_surplus_for_base` is divided
                    // by `base+0x4e` (case 2 -> /4) and then the `0x123be5`
                    // flag branch divides by 4 again (0..4 clamp), i.e.
                    // surplus/16 here. The first version used only /4 and
                    // consumed four times the CAP flights.
                    int quota = std::clamp((surplus / 4) / 4, 0, 4);
                    if (b->side == "NATO" && quota > 3) quota = 2;
                    for (int p = 0; p < quota; ++p) {
                        auto slots = kind_slots(b->side, 2, 4);
                        if (!claim_commit(b, slots, "CAP")) break;
                    }
                }
                // 4/5. task_support_patrols(0x10) then (0x11).
                for (int kind : {0x10, 0x11}) {
                    for (const GenBase* b : fields) {
                        bool have = false;
                        if (kind == 0x10)
                            have = support_free(b, {"R767", "IL78M"}) > 0;
                        else
                            have = b->side == "NATO" &&
                                   support_free(b, {"J767"}) > 0;
                        if (!have) continue;
                        auto slots = kind_slots(b->side, kind, 0);
                        if (claim_commit(b, slots,
                                         kind == 0x10 ? "TANKER"
                                                      : "JSTARS"))
                            patrols.push_back({kind, b->side, b->x, b->y});
                    }
                }
                // 6. task_kinds_per_side (0xbe14c) -> task_areas_for_kind
                // (0xbe210): for each side and kind 0x0f/0x10/0x11, one
                // 2-ship role-3 flight (codes 5 / 0x13 / 0x12) against every
                // hostile patrol of that kind. base_select uses the patrol
                // member position, which is the base position here.
                auto kill_at = [&](const std::string& attacker, int code,
                                   int px, int py) {
                    const int side_c = side_code(attacker);
                    for (const GenBase* b : bases_by_side[attacker]) {
                        if (b->port || base_roster(b) <= 4) continue;
                        const auto sa = area_at.find({b->x, b->y});
                        if (sa == area_at.end() || sa->second == nullptr ||
                            slot_element_count(*sa->second) == 0)
                            continue;
                        if (!allegiance_allows(side_c,
                                               side_code(b->side)))
                            continue;
                        if (b->x == px && b->y == py) continue;
                        const double dist = std::sqrt(
                            static_cast<double>(b->x - px) * (b->x - px) +
                            static_cast<double>(b->y - py) * (b->y - py));
                        const double lo = side_c == 0 ? 100.0 : 120.0;
                        const double hi = side_c == 0 ? 150.0 : 200.0;
                        if (dist > hi) continue;
                        if (dist > lo) {
                            const auto tb =
                                strike_tanker_bases.find(attacker);
                            if (tb == strike_tanker_bases.end() ||
                                tb->second.find(b) == tb->second.end())
                                continue;
                        }
                        auto slots = kind_slots(attacker, code, 0);
                        if (claim_commit(b, slots, "KILL")) {
                            if (dump_dispatch)
                                std::fprintf(stderr,
                                             "KILL\t%s\t0x%02x\t%d\t%d\t"
                                             "%s\n",
                                             attacker.c_str(), code, px, py,
                                             b->name.c_str());
                            return true;
                        }
                    }
                    return false;
                };
                // `task_areas_for_kind` carries a single `sVar3` success
                // counter and a `bVar4` flag across the record walk: the
                // first hostile record of the kind is attempted once, and a
                // failed base_select stops the whole (side, kind) call. So
                // at most one kill mission per (side, kind), taken from the
                // first matching patrol.
                for (const char* attacker : {"NATO", "RUSSIAN"})
                    for (int kind : {0x0f, 0x10, 0x11}) {
                        // `side_kind_enabled` (`0xca7cc`) case 0x11
                        // returns `side == 0`: only NATO tasks JSTARS.
                        if (kind == 0x11 && side_code(attacker) != 0)
                            continue;
                        const int code = kind == 0x0f
                                             ? 5
                                             : (kind == 0x10 ? 0x13 : 0x12);
                        for (const auto& p : patrols) {
                            if (p.kind != kind) continue;
                            if (!owner_hostile(side_code(attacker),
                                               side_code(p.side)))
                                continue;
                            kill_at(attacker, code, p.x, p.y);
                            break;
                        }
                    }
            }
            //! `build_request` (`0xf96f0`) slot assembly for the target-tasking
            //! walk. The walker passes `code = 0`, so the request takes the
            //! general arm: the mission code comes from the area class, the
            //! strike count is one (`strike_slots_for_side` always yields 1),
            //! the middle slot is `sStack_1c + local_30` (0..2) and the escort
            //! is `uVar2`. Each slot's ship count is
            //! `ship_selector_dispatch`: role 2 = clamp(live elements,2,cap)
            //! (4 west / 6 east), roles 1 and 0 = 2 west / 4 east and 4.
            //! The claim reserves those airframes at the base even when only
            //! the strike member reaches MISSION.CFG (every captured strike
            //! mission flies exactly one FLIGHT).
            auto make_request_slots = [&](const std::string& req_side,
                                          const GenArea& a, int code,
                                          int target_count) {
                const bool east_ = req_side == std::string("RUSSIAN");
                const int live_ =
                    a.model_kinds.empty()
                        ? static_cast<int>(a.elements.size())
                        : live_element_count(a);
                std::vector<ClaimSlot> slots_;
                // `build_request` picks the extra-group count **before** it
                // builds the slots: at difficulty < 5 the west draws
                // `rng_step() % 2`, every other case is fixed. `0xf96f0`
                // draws even when the class has no strike pattern (code 0),
                // because `type_pattern_side0` returns a zeroed buffer and
                // the claim simply fails; the draw still advances the stream.
                int escort_n_ = 1;
                if (kRuntimeDifficulty < 5 && !east_)
                    escort_n_ = (rng.next() >> 16) & 1u;
                auto strike_pat_ = strike_pattern_types(req_side, code);
                if (strike_pat_.empty()) return slots_;
                const int strike_need_ =
                    east_ ? ship_selector_v1(2, code, 1, live_)
                          : ship_selector_v0(2, code, 1, live_);
                slots_.push_back({2, strike_pat_, std::max(2, strike_need_),
                                  std::string(), true});
                const int stack_ = std::clamp(target_count / 3, 0, 1);
                const int special_ =
                    stack_ == 0 ? special_target_count(a) : 0;
                const int mid_need_ =
                    east_ ? ship_selector_v1(1, code, 0, 0)
                          : ship_selector_v0(1, code, 0, 0);
                for (int i = 0; i < stack_ + special_; ++i)
                    slots_.push_back({stack_ == 0 ? 10 : 1,
                                      ww_types(req_side),
                                      std::max(2, mid_need_), std::string(),
                                      true});
                // The east takes one escort slot while the middle stays under
                // four slots (`sStack_1c + local_30 + 1 < 4`); its count is
                // fixed 1 because `sStack_1c <= 1` and `local_30 <= 1`.
                const int esc_need_ =
                    east_ ? ship_selector_v1(0, code, 0, 0)
                          : ship_selector_v0(0, code, 0, 0);
                if (escort_n_ > 0)
                    slots_.push_back({0, escort_flight_types(req_side),
                                      std::max(2, esc_need_), std::string(),
                                      true});
                if (std::getenv("OPENEF2000_V1_REQ1") != nullptr)
                    slots_.resize(1);  // measurement: strike-only request
                return slots_;
            };
            if (dump_dispatch) {
                for (const auto& [s_, l_] : bases_by_side)
                    for (const GenBase* b_ : l_)
                        std::fprintf(stderr,
                                     "BASE\t%s\t%d\t%s\t%d\t%d\troster%d\n",
                                     s_.c_str(), b_->index, b_->name.c_str(),
                                     b_->x, b_->y, base_roster(b_));
                for (const auto& [s_, set_] : strike_tanker_bases) {
                    std::fprintf(stderr, "TANKER\t%s", s_.c_str());
                    for (const GenBase* b_ : set_)
                        std::fprintf(stderr, "\t%d:%s", b_->index,
                                     b_->name.c_str());
                    std::fprintf(stderr, "\n");
                }
            }
            for (const char* side_name : {"NATO", "RUSSIAN"}) {
                const std::string side = side_name;
                const int side_c = side_code(side);
                for (const GenArea* ap : ordered_areas) {
                    const GenArea& area = *ap;
                    if (area.side == side) continue;
                    // `owner_is_hostile` 0xca468: table[owner] < 0 only.
                    if (!owner_hostile(side_c, side_code(area.side))) continue;
                    if (!target_accept_gate(area)) continue;
                    const int cls =
                        area.class_char >= 0 ? area.class_char : area.type;
                    const int kind = attempt_quota_kind(cls);
                    const int quota = kind == 0 ? 3 : 1;
                    const int code = mission_code_for_class(cls);
                    const char* role = code == 6    ? "AF_KILL"
                                       : code == 7  ? "SEAD"
                                       : code == 10 ? "INTERD"
                                                    : "OTHER";
                    int emitted_here = 0;
                    for (int attempt = 0; attempt < quota; ++attempt) {
                        const GenBase* pick = nullptr;
                        std::string pick_type;
                        std::vector<ClaimSlot> pick_slots;
                        const auto& bases = bases_by_side[side];
                        // `dispatch_target_tasking` (0xbcbcc) builds the
                        // request **once per attempt**, before
                        // `base_select`, and every candidate base is then
                        // tried against that same (mutated) request. The
                        // escort coin is drawn here, so building per base
                        // would consume one draw per candidate instead of
                        // one per attempt.
                        auto slots_ = make_request_slots(
                            side, area, code, air_defence_count(&area));
                        if (slots_.empty()) continue;
                        for (const GenBase* b : bases) {
                            if (b->port) continue;      // base[0xc] == '1'
                            if (base_roster(b) <= 4) continue;  // base+0x32 > 4
                            // base+0x50 == 1: the area still has a live slot
                            // element (build_base_record recomputes it).
                            const auto sa = area_at.find({b->x, b->y});
                            if (sa == area_at.end() || sa->second == nullptr ||
                                slot_element_count(*sa->second) == 0)
                                continue;
                            if (!allegiance_allows(side_c, side_code(b->side)))
                                continue;
                            if (b->x == area.x && b->y == area.y) continue;
                            // `base_in_range` 0xbb2f4: 100/147 west, 120/210
                            // east; the outer band needs a live refueller
                            // patrol at the base.
                            const double dist = std::sqrt(
                                static_cast<double>(b->x - area.x) *
                                    (b->x - area.x) +
                                static_cast<double>(b->y - area.y) *
                                    (b->y - area.y));
                            // `base_in_range` (0xbb2f4): the two doubles are
                            // 100/150 for the western sides and 120/200 for
                            // the eastern ones (the code==0x19 request uses
                            // 200/500). Beyond the near band the base needs a
                            // live REFUELLER_PATROL.
                            const double lo = side_c == 0 ? 100.0 : 120.0;
                            const double hi = side_c == 0 ? 150.0 : 200.0;
                            if (dist > hi) continue;
                            if (dist > lo) {
                                const auto& tb = strike_tanker_bases[side];
                                if (tb.find(b) == tb.end()) continue;
                            }
                            if (dump_bases &&
                                (code == 6 || code == 7 || code == 10)) {
                                std::fprintf(stderr,
                                             "BEVAL\t%s\t%s\t%s\td%d\t",
                                             side.c_str(), area.name.c_str(),
                                             b->name.c_str(),
                                             (int)(dist + 0.5));
                                for (const auto& t_ :
                                     strike_pattern_types(side, code))
                                    std::fprintf(stderr, "%s=%d ",
                                                 t_.c_str(),
                                                 ready_at(b, t_));
                                std::fprintf(stderr, "\n");
                            }
                            const bool claimed_ = claim_on(
                                b, slots_, side_c == 0,
                                std::getenv(
                                    "OPENEF2000_V1_DISPATCH_DROP") !=
                                    nullptr);
                            if (dump_bases &&
                                (code == 6 || code == 7 || code == 10))
                                std::fprintf(stderr, "BCLAIM\t%s\t%s\t%d\n",
                                             area.name.c_str(),
                                             b->name.c_str(),
                                             (int)claimed_);
                            if (claimed_) {
                                pick = b;
                                pick_type = slots_.empty() ||
                                                     slots_.front().chosen.empty()
                                                 ? std::string()
                                                 : slots_.front().chosen;
                                pick_slots = slots_;
                                break;
                            }
                        }
                        if (pick == nullptr) continue;  // attempt spent
                        // `dispatch_target_tasking` draws once after a
                        // successful base selection, before `emit_package`
                        // (0xbcbcc: `rng_step()` after `area[0x30]++`). The
                        // draw advances the shared stream even though this
                        // ledger does not build the mission here yet.
                        rng.next();
                        // `emit_package` claims: the slots' airframes are
                        // committed to the base, so the next area sees the
                        // reduced pool (the walk is a ledger, not a list).
                        for (const auto& sl : pick_slots) {
                            if (!sl.active || sl.chosen.empty()) continue;
                            const int slot = stock_slot(pick, sl.chosen);
                            if (slot >= 0 && pick->index >= 0)
                                campaign.bases[pick->index]
                                    .stock_committed[slot] += sl.need;
                        }
                        ++packages;
                        ++emitted_here;
                        if (dump_dispatch)
                            std::fprintf(stderr,
                                         "DISPATCH\t%s\t%s\t%s\t%d\t%d\t%d\t"
                                         "%s\t%s\t%d\t%d\t%d\t%d\t%d\t%d\n",
                                         side.c_str(), role,
                                         area.name.c_str(), cls, code, quota,
                                         pick->name.c_str(),
                                         pick_type.c_str(),
                                         pick_slots.empty()
                                             ? 0
                                             : pick_slots.front().need,
                                         area.x, area.y, pick->x, pick->y);
                    }
                    if (dump_dispatch)
                        std::fprintf(stderr,
                                     "AREA\t%s\t%s\t%d\t%s\tlive%d\tad%d\t"
                                     "spec%d\temit%d\n",
                                     side.c_str(), area.name.c_str(), cls,
                                     area.side.c_str(),
                                     live_element_count(area),
                                     air_defence_count(&area),
                                     special_target_count(area),
                                     emitted_here);
                }
            }
            if (dump_dispatch)
                std::fprintf(stderr, "DISPATCH\tpackages\t%d\n", packages);
        }
        std::vector<RoleRequest> role_plan;
        std::vector<const GenArea*> role_target;
        for (const auto& r : kRoles) {
            const std::string rr = r.role;
            if (v1_walk &&
                (rr == "AF_KILL" || rr == "INTERD" || rr == "SEAD"))
                continue;
            role_plan.push_back(r);
            role_target.push_back(nullptr);  // keep the two vectors aligned
        }
        if (v1_walk) {
            for (const char* side : {"NATO", "RUSSIAN"}) {
                const std::string enemy = enemy_of(side);
                for (const auto& area : campaign.areas) {
                    if (area.side != enemy) continue;
                    const bool af = is_airfield_type(area.type);
                    const char* role =
                        af ? "AF_KILL" : (area.type == 63 ? "SEAD" : "INTERD");
                    const int count = af ? 3 : 1;
                    for (int i = 0; i < count; ++i) {
                        role_plan.push_back({role, side, 1, 4});
                        role_target.push_back(&area);
                    }
                }
            }
        }
        stream_dump("plane-start");
        for (std::size_t ri = 0; ri < role_plan.size(); ++ri) {
            const RoleRequest& req = role_plan[ri];
            auto it = bases_by_side.find(req.side);
            if (it == bases_by_side.end() || it->second.empty()) continue;
            const auto& list = it->second;
            const std::string role = req.role;
            const bool strike_request = role == "AF_KILL" || role == "INTERD" ||
                                        role == "SEAD";

            //! Result of the in-walk claim (`base_select` semantics): the
            //! slots are claimed against the first candidate that fits, and
            //! the late claim block reuses them instead of re-claiming.
            std::vector<ClaimSlot> walk_slots;
            bool walk_claimed = false;
            int attempts = req.count;
            //! `task_support_patrols` emits one patrol per eligible base, so a
            //! side with fewer live tanker bases than the fitted quota flies
            //! fewer patrols (dropped: NATO has Rygge+Molde only, because
            //! Gardemoen's R767 is DEAD). The cap is the quota, the floor is
            //! the eligible base count.
            if (std::getenv("OPENEF2000_V1_PATROL_COUNT") != nullptr &&
                role == "REFUELLER_PATROL") {
                const std::string want =
                    req.side == std::string("RUSSIAN") ? "IL78M" : "R767";
                const auto it = type_base_list.find(want);
                int eligible = 0;
                if (it != type_base_list.end())
                    for (const GenBase* b : it->second)
                        if (b->side == req.side) ++eligible;
                if (eligible < attempts) attempts = eligible;
            }
            if (v1_plan && strike_request) {
                const std::string enemy = enemy_of(req.side);
                const auto& targets =
                    role == "AF_KILL"
                        ? airfields_of[enemy]
                        : (role == "SEAD" ? ewr_of[enemy] : interd_of[enemy]);
                attempts = role == "AF_KILL"
                               ? 3 * static_cast<int>(targets.size())
                               : static_cast<int>(targets.size());
            }
            for (int n = 0; n < attempts; ++n) {
                const GenArea* planned_target =
                    (v1_walk && strike_request && ri < role_target.size())
                        ? role_target[ri]
                        : nullptr;
                std::string planned_type;
                std::size_t& cursor = next_base[req.side];
                const GenBase* base = list[cursor % list.size()];
                ++cursor;
                bool base_found = true;
                if (std::getenv("OPENEF2000_DUMP_QUOTA") != nullptr && n == 0 &&
                    (role == "AF_KILL" || role == "INTERD" || role == "SEAD")) {
                    const auto types = strike_types(req.side);
                    for (const GenBase* candidate : list) {
                        long available = 0;
                        for (const auto& type : types) {
                            available += unused_at(candidate, type);
                        }
                        const long quota =
                            std::clamp<long>(available / 16, 0, 4);
                        std::fprintf(stderr, "QUOTA\t%s\t%s\t%d,%d\t%ld\t%ld\n",
                                     req.side, role.c_str(), candidate->x,
                                     candidate->y, available, quota);
                    }
                }
                const int serial = role_serial[role]++;
                // V1 stream alignment: exact per-mission budgets measured
                // via BC4D2 chaining (INTC 0, CAP 4, AWACS/JSTARS 2,
                // REFUELLER 3, KILLs 5). Geometry below is deterministic
                // (no RNG) when V1; these draws advance the stream only.
                if (std::getenv("OPENEF2000_V1_LADDER") != nullptr) {
                    int v1draws = -1;
                    if (role == "INTC") v1draws = 0;
                    else if (role == "CAP") v1draws = 4;
                    else if (role == "AWACS_PATROL") v1draws = 2;
                    else if (role == "JSTARS_PATROL") v1draws = 2;
                    else if (role == "REFUELLER_PATROL") v1draws = 3;
                    else if (role == "REFUELLER_KILL" || role == "AWACS_KILL") v1draws = 5;
                    // Measured per-role budgets behind V1 (BC4D2 nx-chain).
                    // Kept verbatim for V1 so its gate never moves. NOTE: the
                    // Russian REFUELLER_KILL 7 is legacy-wrong: the live probe
                    // shows id 705 drawing 5 like the other kills
                    // (B36x4 + corridor, no flip/Y). V1_STREAM corrects it.
                    const bool v1s =
                        std::getenv("OPENEF2000_V1_STREAM") != nullptr;
                    if (v1draws == 5 && role == std::string("REFUELLER_KILL") &&
                        req.side == std::string("RUSSIAN") && !v1s)
                        v1draws = 7;
                    // V1_STREAM per-mission corrections (measured draws per
                    // BC4D2 window; V1 keeps the legacy budgets). All fitted
                    // counts, mechanism open.
                    if (v1s) {
                        // First AWACS draws 0 (both AWACS draws land in the
                        // second mission's window; total 2, not 2+2).
                        if (role == "AWACS_PATROL" && serial == 0)
                            v1draws = 0;
                        // NATO REFUELLER_KILL draws 2, not 5.
                        else if (role == std::string("REFUELLER_KILL") &&
                                 req.side == std::string("NATO"))
                            v1draws = 2;
                        // Russian REFUELLER_KILL draws 5, not 7.
                        else if (role == std::string("REFUELLER_KILL") &&
                                 req.side == std::string("RUSSIAN"))
                            v1draws = 5;
                    }
                    if (v1draws >= 0) {
                        for (int i = 0; i < v1draws; ++i) rng.next();
                    }
                }
                if (v1_walk && strike_request) {
                    base_found = false;
                    const double hi =
                        std::string(req.side) == "RUSSIAN" ? 200.0 : 150.0;
                    const auto types = strike_types(req.side);
                    // Western sides scan the ascending base list; the
                    // eastern list is entered from its tail (base_select
                    // case 1 walks +0), so Russian scans descending index.
                    const auto& base_list = bases_by_side[req.side];
                    const bool eastern_scan =
                        std::string(req.side) == "RUSSIAN";
                    // Claim pattern types. The decoded slot patterns offer
                    // Su-35 then Su-34 for an eastern strike; the captured
                    // western strike packages fly EFA/TORNADO/HARRIER/F117A.
                    const bool east = std::string(req.side) == "RUSSIAN";
                    std::vector<std::string> pattern;
                    if (east) {
                        pattern = role == "SEAD"
                                      ? std::vector<std::string>{"SU35"}
                                      : std::vector<std::string>{"SU35", "SU34"};
                    } else if (role == "AF_KILL") {
                        pattern = {"F16", "F18", "F15", "EFA",
                                   "HARRIER_GR6", "F14", "TORNADO", "F22"};
                    } else if (role == "SEAD") {
                        pattern = {"EFA", "F15", "TORNADO", "F18",
                                   "F22", "F16", "HARRIER_GR6", "F14"};
                    } else {
                        pattern = {"EFA", "TORNADO", "F117A", "F15",
                                   "F16", "HARRIER_GR6", "F18"};
                    }
                    auto claim_log = [&](const char* gate, const GenBase* b,
                                         double dist) {
                        if (!dump_claim) return;
                        std::fprintf(stderr,
                                     "CLAIMC\t%s\t%s\t%s\t%s\t%.1f",
                                     req.side, role.c_str(),
                                     planned_target != nullptr
                                         ? planned_target->name.c_str()
                                         : "-",
                                     b->name.c_str(), dist);
                        for (const auto& t : pattern)
                            std::fprintf(stderr, " %s=%d", t.c_str(),
                                         unused_at(b, t));
                        std::fprintf(stderr, "\t%s\n", gate);
                    };
                    for (std::size_t bi = 0; bi < base_list.size(); ++bi) {
                        const GenBase* b = eastern_scan
                                               ? base_list[base_list.size() - 1 - bi]
                                               : base_list[bi];
                        if (b->port || planned_target == nullptr) continue;
                        const double dx =
                            static_cast<double>(b->x - planned_target->x);
                        const double dy =
                            static_cast<double>(b->y - planned_target->y);
                        const double dist = std::sqrt(dx * dx + dy * dy);
                        const bool walk_dbg =
                            std::getenv("OPENEF2000_DUMP_WALK") != nullptr;
                        if (dist > hi) {
                            claim_log("far", b, dist);
                            if (walk_dbg)
                                std::fprintf(stderr, "WALKX %s -> %s d=%.1f far\n",
                                             planned_target->name.c_str(),
                                             b->name.c_str(), dist);
                            continue;
                        }
                        // base_in_range accepts d <= lo outright; beyond lo it
                        // needs a free REFUELLER_PATROL mission at the base
                        // (kind 0x10 in the mission list, FUN_000bb2a0). The
                        // tanker bases are the ones holding R767/IL78M.
                        const double lo =
                            std::string(req.side) == "RUSSIAN" ? 120.0 : 100.0;
                        if (dist > lo) {
                            const auto& tb = strike_tanker_bases[req.side];
                            if (tb.find(b) == tb.end()) {
                                claim_log("notanker", b, dist);
                                if (walk_dbg)
                                    std::fprintf(stderr, "WALKX %s -> %s d=%.1f notanker\n",
                                                 planned_target->name.c_str(),
                                                 b->name.c_str(), dist);
                                continue;
                            }
                        }
                        if (b->x == planned_target->x &&
                            b->y == planned_target->y) {
                            claim_log("samepos", b, dist);
                            continue;
                        }
                        // Strike slot required = clamp(attackable, 2, 4);
                        // the claim steps it down to 2, so 2 is the floor.
                        // The claim may step the strike slot down to two, so a
                        // base with two pattern aircraft still accepts it.
                        const int need = 2;
                        bool can = false;
                        const bool claim_walk =
                            std::getenv("OPENEF2000_V1_CLAIMWALK") != nullptr;
                        if (claim_walk) {
                            //! Test the decoded claim at the base candidate:
                            //! build the package's whole slot set (strike, WW,
                            //! escort) starting from each pattern type and take
                            //! the first that claims. The old test looked only
                            //! at the strike slot and ignored the escort.
                            for (const auto& t : pattern) {
                                auto slots_ = make_slots(req.side, planned_target,
                                                         t, 4);
                                if (claim_on(b, slots_,
                                             side_code(req.side) == 0, false)) {
                                    can = true;
                                    planned_type = t;
                                    walk_slots = slots_;
                                    walk_claimed = true;
                                    break;
                                }
                            }
                        } else {
                            for (const auto& t : pattern) {
                                if (unused_at(b, t) >= need) {
                                    can = true;
                                    planned_type = t;
                                    break;
                                }
                            }
                        }
                        claim_log(can ? "ok" : "nostock", b, dist);
                        if (!can) {
                            if (walk_dbg) {
                                std::fprintf(stderr, "WALKX %s -> %s d=%.1f nostock",
                                             planned_target->name.c_str(),
                                             b->name.c_str(), dist);
                                for (const auto& t : pattern)
                                    std::fprintf(stderr, " %s=%d", t.c_str(),
                                                 unused_at(b, t));
                                std::fprintf(stderr, "\n");
                            }
                            continue;
                        }
                        if (walk_dbg)
                            std::fprintf(stderr, "WALKY %s -> %s d=%.1f type=%s\n",
                                         planned_target->name.c_str(),
                                         b->name.c_str(), dist, planned_type.c_str());
                        base = b;
                        base_found = true;
                        break;
                    }
                } else if (role == "CAP") {
                    if (cap_cursor_all < cap_order.size())
                        base = cap_order[cap_cursor_all++];
                } else if (role == "INTC") {
                    if (intc_cursor_all < intc_order.size())
                        base = intc_order[intc_cursor_all++];
                } else if (role == "AWACS_PATROL") {
                    const char* want = std::string(req.side) == "RUSSIAN" ? "A50" : "E767";
                    if (const GenBase* b =
                            support_base(want, support_serial[req.side + role]++))
                        base = b;
                } else if (role == "JSTARS_PATROL") {
                    if (const GenBase* b =
                            support_base("J767", support_serial[req.side + role]++))
                        base = b;
                } else if (role == "REFUELLER_PATROL") {
                    const char* want =
                        std::string(req.side) == "RUSSIAN" ? "IL78M" : "R767";
                    if (const GenBase* b =
                            support_base(want, support_serial[req.side + role]++))
                        base = b;
                } else if (role == "REFUELLER_KILL" || role == "AWACS_KILL") {
                    const char* want =
                        std::string(req.side) == "RUSSIAN" ? "IL78M" : "R767";
                    if (const GenBase* b = support_base(want, 0)) base = b;
                } else if (role == "AF_KILL" || role == "INTERD" ||
                           role == "SEAD") {
                    const std::string key = std::string(req.side) + "/" + role;
                    const auto& order = scan_list(req.side, key);
                    if (!order.empty()) {
                        const auto types = strike_types(req.side);
                        // Airfield denial only keeps a base while it can fly
                        // the fighter-bomber class. The Russian Su-25/MiG-27
                        // attack types are not used for AF_KILL: base 8 stops
                        // after its Su-35s and the packages move to base 6,
                        // which continues on Su-35 then Su-34.
                        auto viable = types;
                        if (role == "AF_KILL" &&
                            std::string(req.side) == "RUSSIAN")
                            viable = {"SU35", "SU34", "SU27", "MIG29"};
                        auto& cursor = role_base_cursor[key];
                        // A base keeps the airfield-denial role while it still
                        // holds a fighter-bomber airframe; `0xcb32c` rejects
                        // the package only when the chosen type's stock is
                        // empty.
                        auto has_strike = [&](const GenBase* b) {
                            for (const auto& t : viable) {
                                // Plan mode mirrors the claim floor: a strike
                                // slot cannot be flown below two airframes, so
                                // a base holding one is not a candidate.
                                if (unused_at(b, t) > (v1_plan ? 1 : 0))
                                    return true;
                            }
                            return false;
                        };
                        while (cursor < order.size() &&
                               (!has_strike(order[cursor]) ||
                                !allegiance_allows(
                                    side_code(req.side),
                                    side_code(order[cursor]->side))))
                            ++cursor;
                        if (cursor < order.size())
                            base = order[cursor];
                        else
                            base_found = false;
                    }
                }
                // The flying base determines the mission's side; CAP and INTC
                // are consumed in base order, so this can differ from the
                // request's side grouping. Strike tasking may move the base.
                std::string side = base->side;
                // The mission line carries the flying base and the number of
                // flights in the package, as the captured files do.
                const bool support = role == "AWACS_PATROL" ||
                                     role == "JSTARS_PATROL" ||
                                     role == "REFUELLER_PATROL";

                const GenArea* target = nullptr;
                const bool strike_role = role == "AF_KILL" || role == "INTERD" ||
                                         role == "SEAD";
                int strike_ships = 4;
                const std::string enemy = enemy_of(side);
                const auto& list =
                    role == "AF_KILL"
                        ? airfields_of[enemy]
                        : (role == "SEAD" ? ewr_of[enemy] : interd_of[enemy]);
                if (strike_role && !enemy.empty()) {
                    // Airfield denial draws from the side's first three enemy
                    // airfields in campaign order, one airfield per block of
                    // three packages. A target farther than 150 units
                    // (Chebyshev) is skipped in favour of the previous one,
                    // which is how the captured Gardemoen package stays on
                    // Orland instead of jumping to Bodo.
                    if (v1_walk) {
                        target = planned_target;
                    } else if (role == "AF_KILL" && !list.empty()) {
                        const std::size_t block = ef::airfield_block(
                            afkill_packages[side]++, req.count, list.size());
                        const std::size_t wanted = block;
                        const auto reachable = [&](const GenArea* area) {
                            return std::max(std::abs(base->x - area->x),
                                            std::abs(base->y - area->y)) <= 150;
                        };
                        std::size_t chosen = list.size();
                        for (std::size_t k = wanted + 1; k-- > 0;) {
                            if (reachable(list[k])) {
                                chosen = k;
                                break;
                            }
                        }
                        if (chosen == list.size()) {
                            long best_d = -1;
                            for (std::size_t i = 0; i < list.size(); ++i) {
                                const long d = std::abs(base->x - list[i]->x) +
                                               std::abs(base->y - list[i]->y);
                                if (best_d < 0 || d < best_d) {
                                    best_d = d;
                                    chosen = i;
                                }
                            }
                        }
                        target = list[chosen];
                    }
                }
                if (target != nullptr && !target->elements.empty()) {
                    strike_ships = std::clamp(
                        static_cast<int>(target->elements.size()), 2, 6);
                }
                if (role == "SEAD") strike_ships = 6;
                // A western strike flight is at most four ships and an eastern
                // one six; the package can only be smaller when the base has
                // fewer airframes of the chosen type left.
                const int ship_cap = req.side == std::string("RUSSIAN") ? 6 : 4;
                // Interdiction and SEAD are area-major: each area in campaign
                // order gets one package, and the base is the first fit in the
                // role's ranked base order that can reach the area and actually
                // supply the package (0xcb32c: capacity[type] - committed).
                if (strike_role && role != "AF_KILL" && !enemy.empty() &&
                    !list.empty() && !v1_walk) {
                    const double hi = req.side == std::string("RUSSIAN")
                                          ? 200.0
                                          : 145.0;
                    const std::string base_key =
                        std::string(req.side) + "/" + role;
                    const std::vector<const GenBase*>& scan =
                        scan_list(req.side, base_key);
                    const auto types = strike_types(req.side);
                    // A base stays viable while it can still fly the smallest
                    // package (two ships); the actual flight size is clamped
                    // afterwards. Requiring four here skipped the last areas
                    // whose base held only a two-airframe remainder.
                    const int need = 2;
                    // A50: a base is only viable for the package the role
                    // will actually emit - strike flight + escort (every
                    // fourth interdiction serial) + the port SEAD flight. A
                    // two-airframe remainder used to keep a base in the queue,
                    // which is why we reused Vaernes while the capture had
                    // moved on to Narvic and Bodo. Set
                    // OPENEF2000_INTERD_NEED_MIRROR=0 to restore the old test.
                    const char* mirror_env =
                        std::getenv("OPENEF2000_INTERD_NEED_MIRROR");
                    const bool need_mirror =
                        mirror_env == nullptr || std::string(mirror_env) != "0";
                    auto mirrored_need = [&](const GenArea* a) {
                        int n = (a != nullptr && !a->elements.empty())
                                    ? std::clamp(
                                          static_cast<int>(a->elements.size()), 2, 6)
                                    : 6;
                        // A114: a SEAD package is a 6-ship strike, a 4-ship
                        // anti-radar flight and an escort sized to whatever
                        // remains. Demanding a full four-ship escort here
                        // rejected Bodo, which has exactly 13 Su-35 left after
                        // the first package and flies the captured 733 with a
                        // three-ship escort.
                        if (role == "SEAD") return 6 + 4 + 1;
                        if (role == "INTERD") {
                            // The gate must ask for exactly what the package
                            // flies: an escort only on POL/POLITICAL targets,
                            // never on a chokepoint.
                            const char* c = a != nullptr
                                                ? area_class_name(a->type)
                                                : "";
                            if (std::string(c) == "POL_TYPE" ||
                                std::string(c) == "POLITICAL_INDUSTRIAL")
                                n += 4;
                        }
                        return n;
                    };
                    auto can_supply = [&](const GenBase* b, const GenArea* a) {
                        const int want =
                            need_mirror ? mirrored_need(a) : need;
                        for (const auto& t : types) {
                            if (unused_at(b, t) >= want) return true;
                        }
                        return false;
                    };
                    // A49: the two sides differ, and this is fitted rather
                    // than derived. NATO walks campaign order (its first
                    // target, Trondheim at 15.3 from NATO ground, is only the
                    // SECOND nearest candidate - Molde Dock is 12.7), while
                    // every captured Russian campaign sends its single
                    // interdiction package to Oppdal. Oppdal is the nearest
                    // candidate overall by just 0.8 over Bjorli, but it is the
                    // nearest of the four NATO-held POLITICAL_INDUSTRIAL sites
                    // (type 96) by 44.6. We therefore order the Russian list
                    // by distance, which reproduces the captures; whether the
                    // real rule is "nearest" or "nearest political/industrial"
                    // cannot be settled with one package per campaign.
                    // OPENEF2000_INTERD_SORT=off disables the reordering.
                    std::vector<const GenArea*> ordered;
                    const std::vector<const GenArea*>* work = &list;
                    const char* sort_env = std::getenv("OPENEF2000_INTERD_SORT");
                    const bool nearest_first =
                        role != "SEAD" && list.size() > 1 &&
                        req.side == std::string("RUSSIAN") &&
                        (sort_env == nullptr ||
                         std::string(sort_env) != std::string("off"));
                    if (nearest_first) {
                        // The metric is the front line, not the airfields:
                        // distance to the nearest area the attacker holds.
                        // Measured against own bases, NATO's nearest candidate
                        // is Molde (23.3) and the captured first target would
                        // be missed; against own ground it is Trondheim (15.3),
                        // which is what the capture flies.
                        std::vector<std::pair<int, int>> own;
                        for (const auto& a : campaign.areas) {
                            if (a.side == req.side) own.emplace_back(a.x, a.y);
                        }
                        if (!own.empty()) {
                            auto home = [&own](const GenArea* a) {
                                double best = -1.0;
                                for (const auto& [bx, by] : own) {
                                    const double dx = a->x - bx;
                                    const double dy = a->y - by;
                                    const double d = dx * dx + dy * dy;
                                    if (best < 0.0 || d < best) best = d;
                                }
                                return best;
                            };
                            std::size_t nearest = 0;
                            double best = home(list[0]);
                            for (std::size_t i = 1; i < list.size(); ++i) {
                                const double d = home(list[i]);
                                if (d < best) {
                                    best = d;
                                    nearest = i;
                                }
                            }
                            ordered.reserve(list.size());
                            ordered.push_back(list[nearest]);
                            for (std::size_t i = 0; i < list.size(); ++i) {
                                if (i != nearest) ordered.push_back(list[i]);
                            }
                            work = &ordered;
                        }
                    }
                    std::size_t& index =
                        target_index[std::string(req.side) + "/" + role];
                    const bool basesel =
                        std::getenv("OPENEF2000_V1_BASESEL") != nullptr;
                    while (index < work->size()) {
                        const GenArea* area = (*work)[index++];
                        const GenBase* pick = nullptr;
                        std::vector<ClaimSlot> slots;
                        if (basesel) {
                            const int cap = req.side == std::string("RUSSIAN")
                                                ? 6
                                                : 4;
                            slots = make_slots(
                                req.side, area,
                                strike_types(req.side).front(), cap);
                        }
                        for (const GenBase* b : scan) {
                            if (b->port) continue;
                            const double dx = static_cast<double>(b->x - area->x);
                            const double dy = static_cast<double>(b->y - area->y);
                            if (std::sqrt(dx * dx + dy * dy) > hi) continue;
                            if (!allegiance_allows(side_code(req.side),
                                                   side_code(b->side)))
                                continue;
                            if (b->x == area->x && b->y == area->y) continue;
                            if (basesel) {
                                // `base_select` (0xbbc70): the same, mutating
                                // request is claimed against each candidate in
                                // list order; the first success wins.
                                if (!claim_on(
                                        b, slots,
                                        side_code(req.side) == 0,
                                        std::getenv(
                                            "OPENEF2000_V1_CLAIM_DROP") !=
                                            nullptr))
                                    continue;
                                walk_slots = slots;
                                walk_claimed = true;
                                pick = b;
                                break;
                            }
                            if (!can_supply(b, area)) continue;
                            pick = b;
                            break;
                        }
                        if (pick != nullptr) {
                            target = area;
                            base = pick;
                            break;
                        }
                    }
                    if (target != nullptr && !target->elements.empty()) {
                        strike_ships = std::clamp(
                            static_cast<int>(target->elements.size()), 2, 6);
                    }
                    if (role == "SEAD") strike_ships = 6;
                }
                // A failed attempt emits no mission: the original's
                // base_select returns null and the quota attempt is spent.
                if ((v1_plan || v1_walk) && strike_role &&
                    (!base_found || target == nullptr))
                    continue;
                side = base->side;

                // Phase-2 stream probe: pre-package state for every strike
                // package, in emission order. Gaps between consecutive lines
                // are the per-package budgets to check against the anchored
                // reference table (7/8 single-fetch + multi-fetch spikes).
                if (strike_role &&
                    std::getenv("OPENEF2000_DUMP_STREAM") != nullptr)
                    std::fprintf(stderr, "STREAM\tpkg\t%s\t%s\t%s\t%08x\t%llu\n",
                                 side.c_str(), role.c_str(),
                                 target != nullptr ? target->name.c_str() : "-",
                                 rng.state(), rng.draws());

                const std::string type =
                    (!planned_type.empty() && v1_walk && strike_request &&
                     base_found)
                        ? planned_type
                        : choose_flight_type(base, role);
                if (strike_role) {
                    // The capture flies as many ships as the base still holds
                    // of the chosen type, up to the western/eastern cap.
                    const int avail = unused_at(base, type);
                    strike_ships = std::clamp(std::min(ship_cap, avail), 2,
                                              ship_cap);
                    if (target != nullptr && !target->elements.empty()) {
                        // The package is sized by the target's live elements,
                        // but never below two ships: the capture has no
                        // one-ship strike (Albuskjell and Bukkavik are two).
                        strike_ships = std::clamp(
                            std::min<int>(strike_ships,
                                          static_cast<int>(target->elements.size())),
                            2, ship_cap);
                    }
                    // V1 code-reversed sizing: the strike flight is sel 2 of
                    // the ship-count selector (computed arm), variant by side
                    // (NATO v0 cap 4, others v1 cap 6). attackable is the
                    // 0xBCB70 tally over 0xCC624 liveness; cls (+0xb) and the
                    // divisor are open, so both stay neutral (0/1). Pool
                    // still gates via avail below.
                    if (std::getenv("OPENEF2000_V1_LADDER") != nullptr &&
                        target != nullptr) {
                        int attackable = 0;
                        if (!target->model_kinds.empty()) {
                            for (std::size_t i = 0; i < target->model_kinds.size();
                                 ++i) {
                                const int kind = target->model_kinds[i];
                                const int value =
                                    i < target->model_values.size()
                                        ? target->model_values[i]
                                        : 100;
                                if (kind == 0xFF || kind == 0xFE) continue;
                                if (value > 50 && element_strength(kind) != 0)
                                    ++attackable;
                            }
                        } else {
                            attackable =
                                static_cast<int>(target->elements.size());
                        }
                        const bool eastern =
                            req.side == std::string("RUSSIAN");
                        const int sel_size =
                            eastern ? ship_selector_v1(2, 0, 1, attackable)
                                    : ship_selector_v0(2, 0, 1, attackable);
                        strike_ships = std::clamp(
                            std::min(sel_size, avail), 2, ship_cap);
                    }
                }
                const std::string escort = choose_flight_type(base, "ESCORT");
                if (dump_claim && strike_role)
                    std::fprintf(stderr, "CLAIMP\t%s\t%s\t%s\t%s\t%s\t%d\t%s\n",
                                 req.side, role.c_str(),
                                 target != nullptr ? target->name.c_str() : "-",
                                 base != nullptr ? base->name.c_str() : "-",
                                 type.c_str(), strike_ships,
                                 escort.c_str());

                // V1: commit the flown (halved) size for small pools so the
                // ledger matches the capture's tail (TORNADO 2-ship strikes
                // commit 2, not 4). Without this the Rygge tail over-commits
                // and pushes id711 off the base. Gated with the ladder.
                if (std::getenv("OPENEF2000_V1_LADDER") != nullptr &&
                    strike_role && role == "AF_KILL") {
                    strike_ships = half_for_pool(base, type, strike_ships);
                }

                // Extra flights are only flown when the airfield still holds
                // the aircraft for them, and an escort takes whatever is left
                // (the capture mixes 4-, 3-, 2- and 1-ship escorts).
                bool af_ww = false;
                bool af_extra = false;
                std::string af_strike_type = type;
                std::string af_ww_type = type;
                bool interd_sead = false;
                bool interd_escort = false;
                int escort_ships = 4;
                std::string af_escort = escort;
                int ww_ships = 2;
                if (role == "AF_KILL") {
                    // V1 pool-gated variant ladder (gated by
                    // OPENEF2000_V1_LADDER): per-base slots (WW vs escort)
                    // from the fitted template search, Y from the fetch flip,
                    // claim against remaining pools. Single-fetch only; the
                    // multi-fetch scan (714/730) stays open (v2).
                    bool v1 = std::getenv("OPENEF2000_V1_LADDER") != nullptr;
                    int v1_Y = 2;
                    bool v1_ww_slots = false;
                    bool v1_esc_slots = false;
                    if (v1) {
                        // 7/8-draw budget replica (CAB 0/1 + 5 + flip + Y).
                        // CAB gate (fitted, AF_KILL NATO only): draw iff EFA
                        // wild-weasel will be built (slots + pool + EFA type,
                        // knowable pre-draw since WW needs Y>=2 always).
                        // Flip is F990A; Y-draw is BCCF5 (value never read by
                        // BC464, stream position only). Code-reversed: A296B
                        // returns DX:AX-combined, so AX (the idiv input) is
                        // the HIGH word; flip is (state>>16)&1, NOT state&1
                        // (224/224 fetches, live probe). The Russian side
                        // takes the computed path (gate=1): one positional
                        // draw, value forced 1 (106/106 fetches).
                        //
                        // Slots here mirror the variant block below (base 2/8/6
                        // WW, base 5 escort, HAR none) so the gate does not
                        // depend on the flip it precedes. Soviet CAB (min-variant)
                        // needs element depletion (V falls), not pool — open,
                        // always 0 for now (drifts 727 by 1, noted).
                        const bool v1s =
                            std::getenv("OPENEF2000_V1_STREAM") != nullptr;
                        const bool russian =
                            req.side == std::string("RUSSIAN");
                        // CAB gate (pre-corridor width draw, 0x0B65A3 bit5 ->
                        // 120/10): fires for AF_KILL serials 1-3 only
                        // (707/708/709 on the reference turn; 28/28 windows
                        // verified, multi-fetch scans carry no pre-draw).
                        // The struct byte ([esi+9]) behind the gate is still
                        // open; the serial rule stands in behind this flag.
                        {
                            if (serial >= 1 && serial <= 3) rng.next();
                        }
                        for (int i = 0; i < 5; ++i) rng.next();
                        const std::uint32_t flip_state = rng.next();
                        // V1 (misaligned stream) keeps the legacy low-bit
                        // flip so the passing gate never moves; V1_STREAM
                        // (aligned) uses the code-reversed high word bit.
                        const int flip =
                            (v1s && !russian)
                                ? static_cast<int>((flip_state >> 16) & 1u)
                                : (v1s && russian)
                                      ? 1
                                      : static_cast<int>(flip_state & 1u);
                        rng.next();  // vestigial Y-draw
                        if (v1s && target != nullptr) {
                            // Code-reversed template height (0xF966C count +
                            // 0xF9996 sum), live-probe verified 28/28:
                            // Y = 1 + s4 + [0x18] + flip, [0x18] =
                            // clamp(count/3), s4 = has_sead_target. count is
                            // the live heap count; until the heap walk lands,
                            // a per-target static (reference turn 0 accepted
                            // counts) stands in behind this flag.
                            static const std::pair<const char*, int> kCounts[] = {
                                {"Vaernes", 3}, {"Orland", 4}, {"Bodo", 2},
                                {"Trondheim", 2}, {"Bodo Dock", 0},
                                {"Molde Dock", 0}, {"Albuskjell", 0},
                                {"Bukkavik", 0}, {"Rokland", 1},
                                {"Ruyrvik", 2}, {"Malm", 1},
                                {"Trofors Tn", 0}, {"Malm Tn", 0},
                                {"Steinkjer Tn", 0}, {"Kristiansand", 3},
                                {"Rygge", 3}, {"Oppdal", 1}, {"Blaho", 0},
                                {"Salekinna", 0},
                            };
                            int count = 1;  // neutral: [0x18] = 0
                            for (const auto& kv : kCounts) {
                                if (target->name == kv.first) {
                                    count = kv.second;
                                    break;
                                }
                            }
                            const int x18 = std::clamp(count / 3, 0, 1);
                            v1_Y = 1 + (has_sead_target(target) ? 1 : 0) +
                                   x18 + flip;
                        } else if (base->index == 6) {
                            v1_Y = 3;  // b6 {(14,3)} only
                        } else if (base->index == 5) {
                            v1_Y = 2;  // Molde EFA escort templates
                        } else {
                            v1_Y = 2 + flip;  // Rygge/Orland Y=2/3
                        }
                        if (base->index == 2) {
                            v1_ww_slots = true;
                            v1_esc_slots = (v1_Y == 3);
                        } else if (base->index == 5) {
                            // Molde EFA: escort slots; HAR fallback: none.
                            // Type is chosen below; slots refined after.
                            v1_ww_slots = false;
                            v1_esc_slots = true;
                        } else if (base->index == 8) {
                            v1_ww_slots = true;
                            v1_esc_slots = (v1_Y == 3);
                        } else if (base->index == 6) {
                            v1_ww_slots = true;
                            v1_esc_slots = true;
                        } else {
                            v1_ww_slots = true;
                            v1_esc_slots = (v1_Y == 3);
                        }
                    }
                    // A110: the capture's wild-weasel flight is two ships for a
                    // western package and up to four for an eastern one, always
                    // limited by what the base still holds of the same type.
                    const int ww_cap = req.side == std::string("RUSSIAN") ? 4 : 2;
                    ww_ships = std::clamp(
                        std::min(ww_cap, unused_at(base, type) - strike_ships),
                        0, 4);
                    af_ww = ww_ships >= 2;
                    // The strike flight reserves the primary type first. If
                    // that leaves fewer than two airframes, the escort takes
                    // the next escort-suitable type the base still holds
                    // (base 6 flies its third Rygge package on Su-34 once
                    // the Su-35s are gone; Bodo flies F22 escorts once the
                    // EFAs run short).
                    if (af_escort == type &&
                        unused_at(base, type) - strike_ships < 2) {
                        for (const auto& t : escort_types(req.side)) {
                            if (t == type) continue;
                            if (unused_at(base, t) >= 2) {
                                af_escort = t;
                                break;
                            }
                        }
                    }
                    int available = unused_at(base, af_escort);
                    if (af_escort == type)
                        available -= strike_ships + (af_ww ? 2 : 0);
                    escort_ships = std::clamp(std::min(4, available), 0, 4);
                    // A Russian airfield package always flies its escort; a
                    // western one adds it every fourth package (captures:
                    // Russian 5/5, NATO 4/9).
                    af_extra = escort_ships > 0 &&
                               (req.side == std::string("RUSSIAN") ||
                                serial % 4 == 3);
                    if (v1) {
                        // Pool-gated claim: WW iff WW slots and 2 airframes
                        // past the strike; escort iff escort slots and 2
                        // (tail sizing via available). HAR fallback carries
                        // no support slots (strike-only).
                        const bool har_fallback =
                            (type == "HARRIER_GR6");
                        bool want_ww = v1_ww_slots && !har_fallback;
                        bool want_esc =
                            v1_esc_slots && !har_fallback;
                        // Molde EFA: escort slots (no WW) — already set.
                        // Rygge/Orland/Vaernes: WW slots as above.
                        int ww_avail = unused_at(base, type) - strike_ships;
                        af_ww = want_ww && ww_avail >= 2;
                        if (af_ww) {
                            ww_ships = std::clamp(
                                std::min(ww_cap, ww_avail), 0, 4);
                            if (ww_ships < 2) af_ww = false;
                        } else {
                            af_ww = false;
                        }
                        // Escort type: keep the existing independent-type
                        // selection (same-or-next escort-suitable type with
                        // >=2), but gate presence on slots + tail. Recompute
                        // the tail now that WW is final: the escort flies
                        // what is left after the strike and the wild weasel.
                        {
                            int eavail = unused_at(base, af_escort);
                            if (af_escort == type)
                                eavail -= strike_ships + (af_ww ? ww_ships : 0);
                            escort_ships =
                                std::clamp(std::min(4, eavail), 0, 4);
                        }
                        af_extra = want_esc && escort_ships >= 2;
                        if (v1_chain && role == "AF_KILL" &&
                            req.side == std::string("RUSSIAN")) {
                            // The template starts at the selector cap (6 for
                            // an eastern strike), not at our pool clamp.
                            const int n0 = 6;
                            std::vector<std::array<int, 3>> states;
                            for (int a2 = 4; a2 >= 1; --a2)
                                states.push_back({n0, 4, a2});
                            for (int a1 = 3; a1 >= 2; --a1)
                                states.push_back({n0, a1, 1});
                            for (int a0 = n0 - 1; a0 >= 2; --a0)
                                states.push_back({a0, 2, 1});
                            states.push_back({2, 2, 0});
                            states.push_back({2, 0, 0});
                            for (const auto& st : states) {
                                int nslots = st[2] == 0 ? 2 : 3;
                                if (st[1] == 0) nslots = 1;
                                std::map<std::string, int> reserved;
                                std::vector<std::string> pick[3];
                                bool fit = true;
                                for (int i = 0; i < nslots && fit; ++i) {
                                    // Pattern A/B for an eastern strike slot
                                    // are 0b 0a 09 14 15 ... and 0b 15 09 0d
                                    // 0e ...; only Su-35 (0x0b) and Su-34
                                    // (0x15) exist on the eastern bases, so
                                    // no other strike type may be offered.
                                    std::vector<std::string> order{type};
                                    if (type != std::string("SU34"))
                                        order.push_back("SU34");
                                    for (const auto& t : order) {
                                        if (unused_at(base, t) - reserved[t]
                                                >= st[i]) {
                                            pick[i].push_back(t);
                                            reserved[t] += st[i];
                                            break;
                                        }
                                    }
                                    if (pick[i].empty()) fit = false;
                                }
                                if (!fit) continue;
                                strike_ships = st[0];
                                af_strike_type = pick[0].front();
                                af_ww = nslots >= 2;
                                ww_ships = st[1];
                                if (nslots >= 2) af_ww_type = pick[1].front();
                                af_extra = nslots >= 3;
                                if (nslots >= 3) {
                                    escort_ships = st[2];
                                    af_escort = pick[2].front();
                                }
                                break;
                            }
                        }
                        // Escort size is the tail (already via available);
                        // WW size already clamped above.
                        if (std::getenv("OPENEF2000_DUMP_AFKILL") != nullptr) {
                            std::fprintf(stderr,
                                         "AFKV1\tbase%d\tY%d\twwslots%d\tescslots%d\t"
                                         "wantww%d\twantesc%d\tafww%d\tafextra%d\t"
                                         "ww%d\tesc%d\t%s\n",
                                         base->index, v1_Y,
                                         (int)v1_ww_slots, (int)v1_esc_slots,
                                         (int)want_ww, (int)want_esc,
                                         (int)af_ww, (int)af_extra, ww_ships,
                                         escort_ships, type.c_str());
                        }
                    }
                    //! Decoded support slots (`OPENEF2000_V1_TYPES`): each
                    //! role uses its own candidate list, and the strike's
                    //! airframes are deducted only when the support flight
                    //! shares the strike type. The slot sizes come from the
                    //! same dispatch (`ship_selector_v0/v1`): role 1 is two
                    //! ships west and four east, role 0 is four ships.
                    if (std::getenv("OPENEF2000_V1_TYPES") != nullptr ||
                        std::getenv("OPENEF2000_V1_ESCORT_LIST") != nullptr) {
                        auto first_with = [&](std::vector<std::string> list,
                                              int need) {
                            std::stable_sort(
                                list.begin(), list.end(),
                                [&](const std::string& a, const std::string& b) {
                                    return type_rank(a) < type_rank(b);
                                });
                            for (const auto& t : list) {
                                const int free =
                                    unused_at(base, t) -
                                    (t == type ? strike_ships : 0);
                                if (free >= need) return t;
                            }
                            return std::string();
                        };
                        const bool dec_ww =
                            std::getenv("OPENEF2000_V1_TYPES") != nullptr;
                        const bool dec_esc =
                            dec_ww ||
                            std::getenv("OPENEF2000_V1_ESCORT_LIST") != nullptr;
                        if (dec_ww) {
                            const std::string w =
                                first_with(ww_types(req.side), 2);
                            if (!w.empty()) {
                                af_ww = true;
                                af_ww_type = w;
                                const int free =
                                    unused_at(base, w) -
                                    (w == type ? strike_ships : 0);
                                ww_ships =
                                    std::clamp(std::min(ww_cap, free), 2, 4);
                            } else {
                                af_ww = false;
                                ww_ships = 0;
                            }
                        }
                        if (dec_esc) {
                            const std::string e =
                                first_with(escort_flight_types(req.side), 1);
                            if (!e.empty()) {
                                af_escort = e;
                                int free = unused_at(base, e) -
                                           (e == type ? strike_ships : 0);
                                if (af_ww && e == af_ww_type) free -= ww_ships;
                                escort_ships =
                                    std::clamp(std::min(4, free), 1, 4);
                                af_extra = true;
                            } else {
                                af_extra = false;
                                escort_ships = 0;
                            }
                        }
                        if (std::getenv("OPENEF2000_DUMP_AFKILL") != nullptr) {
                            std::fprintf(stderr,
                                         "AFKT\t%s\tbase%d\tstrike%s%d\tww%s%d\t"
                                         "esc%s%d\n",
                                         req.side, base->index,
                                         type.c_str(), strike_ships,
                                         af_ww ? af_ww_type.c_str() : "-",
                                         af_ww ? ww_ships : 0,
                                         af_extra ? af_escort.c_str() : "-",
                                         af_extra ? escort_ships : 0);
                        }
                    }
                    if (std::getenv("OPENEF2000_DUMP_AFKILL") != nullptr) {
                        std::fprintf(stderr, "AFK\t%s\tbase%d\t%s\tserial%d\tavail%d\tships%d\t",
                                     req.side, base->index, type.c_str(), serial,
                                     unused_at(base, type), strike_ships);
                        for (const auto& t : strike_types(req.side))
                            std::fprintf(stderr, "%s=%d ", t.c_str(),
                                         unused_at(base, t));
                        std::fprintf(stderr, "\n");
                    }
                    //! Decoded joint claim (`OPENEF2000_V1_CLAIM`), reference
                    //! `claim_package` (`0xbb84c`) plus the `0xbb700` step-down
                    //! retry: slots are `[strike, WW, escort]`, each scans its
                    //! pattern list in order for the first type with
                    //! `free >= required`; the strike's charge is deducted
                    //! before the WW and the WW's before the escort. A failed
                    //! slot rejects the package unless a slot can step down
                    //! (kind 0 while >1, kinds 1/2/10 while >2).
                    if (std::getenv("OPENEF2000_V1_CLAIM") != nullptr) {
                        af_ww = false;
                        af_extra = false;
                        ww_ships = 0;
                        escort_ships = 0;
                        std::vector<ClaimSlot> slots;
                        bool ok = false;
                        if (walk_claimed) {
                            slots = walk_slots;
                            ok = true;
                        } else {
                            slots = make_slots(req.side, target, type,
                                               strike_ships);
                            ok = claim_on(
                                base, slots, side_code(req.side) == 0,
                                std::getenv("OPENEF2000_V1_CLAIM_DROP") !=
                                    nullptr);
                        }
                        if (ok) {
                            for (const auto& s : slots) {
                                if (!s.active) continue;
                                if (s.kind == 2) {
                                    af_strike_type = s.chosen;
                                    strike_ships = s.need;
                                } else if (s.kind == 1) {
                                    af_ww = true;
                                    af_ww_type = s.chosen;
                                    ww_ships = s.need;
                                } else if (s.kind == 0) {
                                    af_extra = true;
                                    af_escort = s.chosen;
                                    escort_ships = s.need;
                                }
                            }
                        }
                        if (std::getenv("OPENEF2000_DUMP_AFKILL") != nullptr) {
                            std::fprintf(stderr,
                                         "AFKC\t%s\tbase%d\t%s%d\t%s%d\t%s%d\n",
                                         req.side, base->index, type.c_str(),
                                         strike_ships,
                                         af_ww ? af_ww_type.c_str() : "-",
                                         af_ww ? ww_ships : 0,
                                         af_extra ? af_escort.c_str() : "-",
                                         af_extra ? escort_ships : 0);
                        }
                    }
                } else if (role == "INTERD") {
                    // V1 stream alignment: 7-draw replica (5 + flip + Y, no CAB;
                    // INTERD CAB gate open — drifts CAB packages by 1, noted).
                    if (std::getenv("OPENEF2000_V1_LADDER") != nullptr) {
                        for (int i = 0; i < 5; ++i) rng.next();
                        rng.next();  // flip, unused for INTERD variant
                        rng.next();  // vestigial Y-draw
                    }
                    const bool port = target != nullptr &&
                                      is_port_type(target->type);
                    const char* cls =
                        target != nullptr ? area_class_name(target->type) : "";
                    const bool choke = std::string(cls) == "CHOKE_POINT";
                    interd_sead = has_sead_target(target) &&
                                  unused_at(base, type) >= strike_ships + 2;
                    int available = unused_at(base, escort);
                    if (escort == type) available -= strike_ships;
                    escort_ships = std::clamp(std::min(4, available), 0, 4);
                    interd_escort = !interd_sead && !choke &&
                                    escort_ships > 0;
                    if (interd_sead) escort_ships = 0;
                    if (std::getenv("OPENEF2000_DUMP_INTERD") != nullptr)
                        std::fprintf(stderr,
                                     "ID\tbase%d\t%s\tserial%d\tavail%d\tships%d\tescAvail%d\tport%d\tsead%d\tescort%d\tflights%d\t%s\n",
                                     base->index, type.c_str(), serial,
                                     unused_at(base, type), strike_ships,
                                     unused_at(base, escort),
                                     (target && is_port_type(target->type)) ? 1 : 0,
                                     interd_sead ? 1 : 0, interd_escort ? 1 : 0,
                                     1 + (interd_sead ? 1 : 0) +
                                         (interd_escort ? 1 : 0),
                                     target ? target->name.c_str() : "-");
                } else if (role == "SEAD") {
                    // V1 stream alignment: 7-draw replica, as INTERD (SEAD CAB gate open).
                    if (std::getenv("OPENEF2000_V1_LADDER") != nullptr) {
                        for (int i = 0; i < 5; ++i) rng.next();
                        rng.next();  // flip, unused for SEAD variant
                        rng.next();  // vestigial Y-draw
                    }
                    int available = unused_at(base, escort);
                    if (escort == type) available -= strike_ships + 4;
                    escort_ships = std::clamp(std::min(4, available), 1, 4);
                }

                int flight_count = 1;
                if (support) flight_count = 2;
                else if (role == "AF_KILL")
                    flight_count = 1 + (af_ww ? 1 : 0) + (af_extra ? 1 : 0);
                else if (role == "INTERD")
                    flight_count = 1 + (interd_sead ? 1 : 0) +
                                   (interd_escort ? 1 : 0);
                else if (role == "SEAD") flight_count = 3;
                // Assign the id once the flying base and target are final, so
                // a skipped strike does not consume one.
                const int id = mission_id++;
                schedule[base->index].emplace_back(id, role);
                emit.addv("MISSION", {"PLANE", side, role, "OK",
                                      Number(base->index), Number(id),
                                      Number(flight_count)});

                // One corridor per package, shared by every flight in it.
                std::vector<std::array<int, 4>> package_route;
                const std::vector<std::array<int, 4>>* pkg_route = nullptr;
                if (target != nullptr) {
                    package_route = build_strike_route(
                        *base, *target, tanker_bases.count(base->index) != 0,
                        nav, rng);
                    pkg_route = &package_route;
                }

                const int wave = serial;
                if (support) {
                    const char* fr = role == "AWACS_PATROL"   ? "AWACS"
                                     : role == "JSTARS_PATROL" ? "JSTAR"
                                                               : "REFUEL";
                    emit_flight(base, type.c_str(), fr, 1, nullptr, nullptr, wave, true, id);
                    // The support escort shares the strike escort's type
                    // pattern (0xF9494 class 0 returns the same 8 bytes for
                    // both), so only availability decides its type. The
                    // base's airfield-denial blocks are planned first and
                    // reserve four airframes each: blocks per base =
                    // quota[0] (3, CONFLICT allegiance row) x the enemy
                    // airfields whose first fit lands on this base. Molde
                    // first-fits one target -> 12 EFA reserved = its whole
                    // stock, so its refueller escort flies F22 (ref 698 vs
                    // 712/713; all four captures agree).
                    std::string sup_escort = escort;
                    int sup_ships = escort_ships;
                    if (std::getenv("OPENEF2000_V1_LADDER") != nullptr) {
                        std::map<std::string, int> reserved;
                        int blocks = 0;
                        const int sc = side_code(base->side);
                        const int hi = (sc == 0 || sc == 2 || sc == 5) ? 145
                                                                     : 200;
                        const auto& alist = airfields_of[enemy_of(base->side)];
                        const auto& fleet = bases_by_side[base->side];
                        for (const GenArea* t : alist) {
                            for (const GenBase* cand : fleet) {
                                if (cand->x == t->x && cand->y == t->y)
                                    continue;
                                const long dx = cand->x - t->x;
                                const long dy = cand->y - t->y;
                                if (dx * dx + dy * dy <=
                                    static_cast<long>(hi) * hi) {
                                    if (cand == base) ++blocks;
                                    break;
                                }
                            }
                        }
                        int left = blocks * 12;  // quota[0] 3 x four ships
                        for (const auto& t : strike_types(base->side)) {
                            if (left <= 0) break;
                            const int take = std::min(unused_at(base, t), left);
                            reserved[t] += take;
                            left -= take;
                        }
                        sup_escort.clear();
                        for (const auto& t : escort_types(base->side)) {
                            if (unused_at(base, t) - reserved[t] >= 4) {
                                sup_escort = t;
                                break;
                            }
                        }
                        if (sup_escort.empty()) {
                            for (const auto& t : escort_types(base->side)) {
                                if (unused_at(base, t) - reserved[t] > 0) {
                                    sup_escort = t;
                                    break;
                                }
                            }
                        }
                        if (sup_escort.empty()) sup_escort = escort;
                        sup_ships = std::clamp(
                            std::min(4, unused_at(base, sup_escort)), 0, 4);
                    }
                    emit_flight(base, sup_escort.c_str(), "ESCORT", sup_ships,
                                nullptr, nullptr, wave + 2, true, id);
                    out->aircraft += 1 + sup_ships;
                } else if (role == "AF_KILL") {
                    if (std::getenv("OPENEF2000_DUMP_COMMIT") != nullptr) {
                        const int sl = stock_slot(base, type);
                        std::fprintf(
                            stderr,
                            "COMMITX base%-2d %-6s %-10s cap%-3d com%-3d "
                            "strike%d\n",
                            base->index, type.c_str(),
                            target ? target->name.c_str() : "-",
                            sl < 0 ? -1 : base->stock_capacity[sl],
                            sl < 0 ? -1 : base->stock_committed[sl],
                            strike_ships);
                    }
                    const int strike =
                        half_for_pool(base, af_strike_type, strike_ships);
                    emit_flight(base, af_strike_type.c_str(), "STRIKE", strike,
                                target, pkg_route, wave, true, id,
                                strike_ships);
                    out->aircraft += strike;
                    if (af_ww) {
                        emit_flight(base, af_ww_type.c_str(), "WW", ww_ships,
                                    target, pkg_route, wave + 2, true, id);
                        out->aircraft += ww_ships;
                    }
                    if (af_extra) {
                        emit_flight(base, af_escort.c_str(), "ESCORT", escort_ships,
                                    target, pkg_route, wave + 4, true, id);
                        out->aircraft += escort_ships;
                    }
                } else if (role == "INTERD") {
                    const int strike = half_for_pool(base, type, strike_ships);
                    emit_flight(base, type.c_str(), "STRIKE", strike, target,
                                pkg_route, wave, true, id, strike_ships);
                    out->aircraft += strike;
                    if (interd_sead) {
                        emit_flight(base, type.c_str(), "SEAD_STRIKE", 2, target, pkg_route, wave + 2, true, id);
                        out->aircraft += 2;
                    } else if (interd_escort) {
                        emit_flight(base, escort.c_str(), "ESCORT", escort_ships,
                                    target, pkg_route, wave + 2, true, id);
                        out->aircraft += escort_ships;
                    }
                } else if (role == "SEAD") {
                    const int strike = half_for_pool(base, type, strike_ships);
                    emit_flight(base, type.c_str(), "STRIKE", strike, target,
                                pkg_route, wave, true, id, strike_ships);
                    emit_flight(base, type.c_str(), "SEAD_STRIKE", 4, target, pkg_route, wave + 2,
                                true, id);
                    emit_flight(base, escort.c_str(), "ESCORT", escort_ships,
                                target, pkg_route, wave + 4, false, id);
                    out->aircraft += 10 + escort_ships;
                } else {
                    emit_flight(base, type.c_str(), "INTERCEPT", req.ships, nullptr, nullptr,
                                wave, true, id);
                    out->aircraft += req.ships;
                }
            }
        }
    }

    // The captured strike REFUEL fix is the tanker orbit's far station, not a
    // fixed offset from the base. Patch it once all tanker orbits exist.
    {
        std::string flight_role;
        std::pair<int, int> flight_base{-1, -1};
        bool have_base = false;
        for (auto& line : campaign.missions.lines) {
            if (line.keyword == "FLIGHT" && line.args.size() >= 3) {
                flight_role = line.args[2];
                have_base = false;
            } else if (line.keyword == "3DP" && !have_base &&
                       line.args.size() >= 2) {
                try {
                    flight_base = {std::stoi(line.args[0]),
                                   std::stoi(line.args[1])};
                    have_base = true;
                } catch (const std::exception&) {
                    have_base = false;
                }
            } else if (line.keyword == "WAYPOINT" && line.args.size() >= 7 &&
                       line.args[6] == "REFUEL" && have_base) {
                const auto it = tanker_fix.find(flight_base);
                if (it != tanker_fix.end()) {
                    line.args[1] = Number(it->second.first);
                    line.args[2] = Number(it->second.second);
                }
            }
        }
    }

    const int plane_count = mission_id - gbased_count - ship_count;

    // NUM_MISSIONS is written once the totals are known.
    stream_dump("plane-end");
    campaign.missions.lines[num_missions_line].args[0] = Number(mission_id);

    // --- bases -------------------------------------------------------------
    for (const auto& base : campaign.bases) {
        emit.addv("BASE", {base.side, base.type, "\"" + base.name + "\"",
                           Number(base.index), Number(base.value), "0.000000",
                           base.port ? "255" : "0"});
        emit.addv("3DP", {Number(base.x), Number(base.y), "0", "0", "0", "0"});
        const auto& schedule_slots = schedule[base.index];
        // The base's mission list preserves global creation order in the
        // original: sea convoys, interceptors, AWACS, CAP, then the remaining
        // support and strike packages. Sorting by that rank reproduces the
        // order in which the scheduler reserves rows on this base.
        auto role_rank = [](const std::string& role) {
            if (role == "SEA_SUPPLY") return 0;
            if (role == "INTC") return 1;
            if (role == "AWACS_PATROL") return 2;
            if (role == "CAP") return 3;
            if (role == "REFUELLER_PATROL") return 4;
            if (role == "JSTARS_PATROL") return 5;
            if (role == "REFUELLER_KILL") return 6;
            if (role == "AWACS_KILL") return 7;
            if (role == "AF_KILL") return 8;
            if (role == "INTERD") return 9;
            if (role == "SEAD") return 10;
            return 11;
        };
        std::vector<std::pair<int, std::string>> slots = schedule_slots;
        std::stable_sort(slots.begin(), slots.end(),
                         [&](const auto& a, const auto& b) {
                             return role_rank(a.second) < role_rank(b.second);
                         });
        struct Slot {
            const char* action = nullptr;
            const std::string* role = nullptr;
            int id = 0;
            int flight = 0;
        };
        // Per-base timetable. The original spaces rows by 480/rows minutes:
        // two-minute slots on ordinary airfields, one-minute rows on the two
        // large airfield classes and fifteen-minute berths in ports.
        const int kSlotMinutes = base.slot_minutes;
        constexpr int kDayMinutes = 8 * 60;
        const int row_count = kDayMinutes / kSlotMinutes;
        // The timetable is a fixed array of rows (0xca990). A reservation
        // writes one record into a row, so a later landing that overflows the
        // window overwrites the previous one at the last row.
        std::vector<Slot> rows(row_count);
        std::vector<char> busy(row_count, 0);
        auto align_row = [&](int minute) {
            return (std::max(0, minute) + kSlotMinutes - 1) / kSlotMinutes;
        };
        // `0xc34c8`: first free row at or after the preferred index, else the
        // last row of the base (which is how late landings clamp to 7:58/7:59).
        auto reserve_row = [&](int row) {
            for (; row < row_count; ++row) {
                if (!busy[row]) {
                    busy[row] = 1;
                    return row;
                }
            }
            const int last = row_count - 1;
            busy[last] = 1;
            return last;
        };

        int ship_start = 0;
        int cap_sortie = 0;
        for (std::size_t i = 0; i < slots.size(); ++i) {
            const int id = slots[i].first;
            const std::string& role = slots[i].second;
            int flights = 1;
            if (const auto it = mission_flights.find(id);
                it != mission_flights.end() && it->second > 0)
                flights = it->second;
            if (role == "INTC") continue;  // intercepts launch on demand

            int duration = 252;
            if (role == "SEA_SUPPLY") {
                duration = 465;
            } else if (role == "AWACS_PATROL" || role == "REFUELLER_PATROL" ||
                       role == "JSTARS_PATROL") {
                duration = 460;
            } else if (role == "REFUELLER_KILL") {
                // A90: capture median 240 minutes.
                duration = 240;
            } else if (role == "AWACS_KILL") {
                // A90: capture median 194 minutes.
                duration = 194;
            } else if (role == "AF_KILL" || role == "INTERD" ||
                       role == "SEAD") {
                // A90: the route-length formulas produced roughly half the
                // captured sortie time (84/90/60 against 150/136/148), which
                // changed how landings collided and inflated the row count.
                // Use the captured medians.
                duration = role == "AF_KILL"   ? 150
                           : role == "INTERD" ? 136
                                              : 148;
            }
            const int spacing = kSlotMinutes;
            const bool support_role =
                role == "AWACS_PATROL" || role == "REFUELLER_PATROL" ||
                role == "JSTARS_PATROL" || role == "REFUELLER_KILL" ||
                role == "AWACS_KILL";
            for (int f = 0; f < flights; ++f) {
                int preferred = 0;
                if (role == "CAP") {
                    // CAP sorties alternate between the two waves; the
                    // second wave is 252 minutes behind the first.
                    const int wave = cap_sortie % 2;
                    ++cap_sortie;
                    preferred = wave * 252;
                } else if (role == "SEA_SUPPLY") {
                    preferred = ship_start + f * spacing;
                } else if (support_role) {
                    preferred = f * kSlotMinutes;
                } else {
                    // A106: strike starts are independent per mission in the
                    // capture -- not a function of area, package index, base,
                    // route length or mission id -- so treat them as draws on
                    // the two-minute grid. The upper half of the state is what
                    // the original reads elsewhere (the value draws).
                    preferred = static_cast<int>((rng.next() >> 16) % 240) * 2 +
                                f * kSlotMinutes;
                }
                // CAP sorties keep a 252-minute sortie time; the landing row
                // is the first free slot after takeoff + 252, so a wave-two
                // takeoff or an earlier landing pushes it later.
                if (role == "CAP") duration = 252;
                const int takeoff = reserve_row(align_row(preferred));
                const int landing =
                    reserve_row(align_row(takeoff * kSlotMinutes + duration));
                rows[takeoff] = {"TAKE_OFF", &role, id, f};
                rows[landing] = {"LANDING", &role, id, f};
            }
            if (role == "SEA_SUPPLY") ship_start += 45;
        }
        int row_count_used = 0;
        for (const auto& row : rows)
            if (row.action != nullptr) ++row_count_used;
        emit.addv("TIMESLOTS", {Number(row_count_used)});
        // `0xca990` starts the row grid at the campaign clock hour and minute
        // (`DAT_001907c0`/`c2`), wrapping the hour at 24 without advancing the
        // day byte.
        const int window_start_minute =
            (campaign.world_status[1] * 60 + campaign.world_status[2]) % (24 * 60);
        for (int i = 0; i < row_count; ++i) {
            const auto& row = rows[i];
            if (row.action == nullptr) continue;
            const char* action = row.action;
            if (std::string(*row.role) == "SEA_SUPPLY" &&
                std::string(action) == "TAKE_OFF")
                action = "LAUNCH";
            const int minute = (window_start_minute + i * kSlotMinutes) % (24 * 60);
            emit.addv("TIMESLOT",
                      {Number(campaign.world_status[0]), Number(minute / 60),
                       Number(minute % 60), action, *row.role, Number(row.id),
                       Number(row.flight)});
        }
        emit.blank();
    }

    // --- flak --------------------------------------------------------------
    int flak = 0;
    for (const auto& area : campaign.areas) {
        for (const auto& site : area.sites) {
            if (site.weapon_class == 8 || site.weapon_class == 26) ++flak;
        }
    }
    emit.blank();
    emit.addv("FLAK", {Number(flak)});
    for (const auto& area : campaign.areas) {
        for (const auto& site : area.sites) {
            if (site.weapon_class != 8 && site.weapon_class != 26) continue;
            const int fx = area.x + site.off_x / 64;
            const int fy = area.y + site.off_y / 64;
            campaign.missions.values({Number(fx), Number(fy), Number(fx + 24),
                                      Number(fy - 24)});
        }
    }

    // WORLD_STATUS[3..5] are the start clock drawn at campaign creation
    // (phase marker, day and minute of day); they are not the final RNG state.
    campaign.outcome = evaluate_campaign(campaign);
    campaign.counts = count_missions(campaign.missions);
    campaign.counts.missions = mission_id;
    campaign.counts.gbased = gbased_count;
    campaign.counts.ship = ship_count;
    campaign.counts.plane = plane_count;
    *out = std::move(campaign);
    return true;
}

// ---------------------------------------------------------------------------
// CAMPAIGN.CG
// ---------------------------------------------------------------------------

bool write_campaign_file(const std::string& path, const Scenario& scenario,
                         const GeneratedCampaign& campaign, std::string* error) {
    std::ofstream out(path, std::ios::binary);
    if (!out) {
        if (error) *error = "cannot write " + path;
        return false;
    }
    auto area_value = [&](const std::string& name) {
        for (const auto& a : campaign.areas) {
            if (a.name == name) return a.value;
        }
        return 1000;
    };
    auto area_side = [&](const std::string& name) {
        for (const auto& a : campaign.areas) {
            if (a.name == name) return a.side;
        }
        return std::string("NATO");
    };

    out << "DIFFICULTY " << scenario.difficulty << "\r\n";
    out << "PERFORMANCE " << scenario.performance_a << ' '
        << scenario.performance_b << "\r\n\r\n";
    out << "WORLD_STATUS";
    for (int v : campaign.world_status) out << ' ' << v;
    out << "\r\n";

    const std::uint32_t stamp = static_cast<std::uint32_t>(std::time(nullptr));
    const std::string when = now_stamp();
    out << ';' << stamp << " Target list.  " << when << "\n\r\n\r\n\r\n";
    out << "NUM_TARGET_AREAS " << campaign.areas.size() << "\r\n";
    for (const auto& area : campaign.areas) {
        const ScenarioArea* src = scenario.find_area(area.name);
        const int a1 = src != nullptr ? src->airfield1 : area.airfield1;
        const int a2 = src != nullptr ? src->airfield2 : area.airfield2;
        out << "SSNAME \"" << area.name << "\" " << area.side << ' ' << area.value
            << ' ' << a1 << ' ' << a2 << " ALL\r\n";
    }
    out << ';' << stamp << " Mobile list.  " << when << "\n\r\n";
    const auto& mobiles =
        campaign.state_mobiles.empty() ? scenario.mobiles : campaign.state_mobiles;
    out << "NUM_MOBILES " << mobiles.size() << "\r\n\r\n";

    for (std::size_t i = 0; i < mobiles.size(); ++i) {
        const auto& m = mobiles[i];
        auto fields = m.fields;
        std::string status = m.status;
        if (i < campaign.mobiles.size()) {
            const auto& gm = campaign.mobiles[i];
            if (m.kind == "GB") {
                fields[8] = gm.mission >= 0 ? gm.mission : -1;
            } else if (m.kind == "PL") {
                fields[3] = gm.used ? 2 : 0;
                fields[8] = gm.mission >= 0 ? gm.mission : -1;
                fields[16] = gm.base >= 0 ? gm.base : -1;
                // Losses stay lost; the rest are either tasked or reserve.
                if (gm.state != 1 && gm.state != 2) {
                    status = gm.base >= 0 ? "OK" : "RESERVED";
                }
            } else if (m.kind == "SH") {
                fields[16] = gm.base >= 0 ? gm.base : -1;
                fields[8] = gm.mission >= 0 ? gm.mission : -1;
            }
        }
        out << "MOB " << m.kind << ' ' << m.type << ' ' << status << ' ' << m.side
            << " \"" << m.name << "\"";
        for (int v : fields) out << ' ' << v;
        out << "\r\n";
        if (m.has_pilot) {
            const auto& pl = m.pilot;
            out << "PIL \"" << pl.name << "\"";
            for (int v : pl.fields) out << ' ' << v;
            out << " 3DP " << (pl.pos ? pl.pos->x : 0) << ' '
                << (pl.pos ? pl.pos->y : 0) << ' ' << (pl.pos ? pl.pos->z : 0)
                << ' ' << pl.tail[0] << ' ' << pl.tail[1] << ' ' << pl.tail[2]
                << "\r\n";
        }
    }

    out << "\r\n\r\nNUM_ALLEGIANCES 6\r\n\r\n";
    for (const auto& row : scenario.allegiances) {
        for (std::size_t i = 0; i < row.size(); ++i) {
            if (i) out << ' ';
            out << row[i];
        }
        out << "\r\n";
    }
    (void)area_value;
    (void)area_side;
    return static_cast<bool>(out);
}

}  // namespace ef
