// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 velteyn

#pragma once

// Campaign generator.
//
// Inputs are the shipped scenario (`CONFLICT.CG`), the previous campaign state
// (`CAMPAIGN.CG`, which carries ownership and damage forward) and the fixed
// target/base table stored in `DID1ST.DAT`. Outputs are a regenerated
// `CAMPAIGN.CG` and a `MISSION.CFG`.
//
// The generator follows the phases recovered from the executable: repair,
// attrition and link passes over the previous state, base construction, air
// defence tasking, air/ship tasking, pilot assignment, then the two writers.

#include "campaign.h"
#include "conflict.h"
#include "mission.h"
#include "ssd.h"

#include <array>
#include <cstdint>
#include <string>
#include <vector>

namespace ef {

//! One record of the fixed 543-entry target/base table.
struct TargetSite {
    std::string name;
    std::string model;
    int x = 0;
    int y = 0;
    int altitude = 0;
    int type = 0;  //!< `;NN` class code (40..47 airfield, 90..95 port, ...)
};

//! Canonical side name for the game's side code (0 = NATO ... 8 = UK).
const char* side_name(int code);

//! Reads the table from the shipped archive. It is stored as a plain-text
//! block inside `DID1ST.DAT` (falling back to `DID.DAT`).
bool load_target_table(const std::string& data_dir,
                       std::vector<TargetSite>* out, std::string* error);

struct GenSettings {
    int difficulty = 6;
    int influence = 1;
    std::uint32_t seed = 0x31415926u;
    //! Draws consumed by the shell before generation starts. It varies with
    //! the session (three in most captured runs, zero in one), so it is a
    //! replay knob rather than a generator rule.
    std::string data_dir;  //!< game data, used to read `.ssd` label tables
    int draw_offset = 0;
    //! Eight-hour campaign steps to advance before generating (0 or more).
    int advance_steps = 0;
    std::array<int, 4> world_status{0, 0, 0, 0};
    std::array<int, 2> clock{0, 0};  //!< campaign day, 8-hour slot
    //! Draws consumed between the two ground-roster passes by the victory/
    //! side evaluation. It is state-dependent (4 on tactcom, 5 on fresh, 9 on
    //! the turn-2 reference), so it is a replay knob until the evaluation is
    //! decoded.
    int between_draws = 9;
};

//! A ground installation placed around a target area.
struct DefenceSite {
    int weapon_class = -1;
    int health = 100;
    int readiness = 100;
    int off_x = 0;  //!< 1/64 map units, printed in the mission 3DP record
    int off_y = 0;
    int a = 0;
    int b = 0;
    int c = 0;
};

//! A target sub-element taken from the installation model.
struct AreaElement {
    int kind = 0;
    int x = 0, y = 0, z = 0;
};

struct GenArea {
    std::string name;
    std::string side;
    std::string model;   //!< `.sss` model name from the table
    int x = 0;
    int y = 0;
    int heading = 0;     //!< model heading (0/90/180/270)
    int type = 0;
    //! Fixed nationality code (1 Russian, 2 Swedish, 3 Finnish, 4 Baltic,
    //! 6 Norwegian ...), independent of the current owner in `side`.
    int nation = 0;
    int value = 1000;
    int airfield1 = 0;
    int airfield2 = 0;
    int map_cell = 0;
    std::vector<DefenceSite> sites;
    std::vector<AreaElement> elements;
    //! Targetable labels the installation model offers before the six-element
    //! cap; the strike selector divides a count of these.
    int element_candidates = 0;
    //! Every label kind of the model, in label order, and the element health
    //! carried from `campstat.cg` (100 when the area is `ALL` or the state is
    //! absent). Used only by the `0xca2e0` target veto.
    std::vector<int> model_kinds;
    std::vector<int> model_values;
    //! Tasking class character and element count from the model's `.ssd`
    //! `TARGET_AREA_DATA` header (the four bytes before the `TARGPOS` run).
    //! -1 when the model carries no header.
    int class_char = -1;
    int class_count = 0;
    bool has_cv = false;
};

struct GenBase {
    std::string name;
    std::string side;
    std::string type;  //!< AIRFIELD or PORT
    int x = 0;
    int y = 0;
    int index = 0;
    int value = 0;
    bool port = false;
    //! Minutes between timetable rows (480 / row count). Ports use 15-minute
    //! berths, the two largest airfield classes 1-minute slots, the rest 2.
    int slot_minutes = 2;
    //! Per-type stock ledger: the original's `mob` (`base+0x33`) and `onm`
    //! (`base+0x37`) byte arrays, allocated and cleared by `0xca990`. The
    //! length comes from the installation class — 39 for an airfield, 18 for
    //! a port, 27 for the 0x0b/0x56 classes — and the index is the aircraft
    //! type slot. `0xcb32c` accepts a package when
    //! `stock_capacity[s] - stock_committed[s] >= requested`.
    std::vector<int> stock_capacity;
    std::vector<int> stock_committed;
    //! Aircraft type occupying each stock slot, in slot order.
    std::vector<std::string> stock_types;
};

struct GenMobile {
    std::size_t source = 0;      //!< index in the scenario mobile list
    int class_id = 0;            //!< ground-type index for GB, role code otherwise
    int side_code = 0;
    int state = 0;
    bool used = false;
    int x = 0;
    int y = 0;
    int area = -1;
    int mission = -1;
    int flight = 0;
    int base = -1;
    int slot = 0;
};

//! War-state evaluation. The loss ratio is the fraction of a side's mobiles
//! marked dead or crippled; the binary compares it against 0.75 (collapse) and
//! 0.95 (destruction). The strategic-target counts that gate the other branch
//! are not modelled yet.
struct CampaignOutcome {
    double loss_ratio[9]{};  //!< indexed by side code
    int units[9]{};
    int losses[9]{};
    bool collapse = false;   //!< any side past the 0.75 threshold
    bool destroyed = false;  //!< any side past the 0.95 threshold
    int worst_side = -1;
};

struct GeneratedCampaign {
    //! Mobile records carried into the new campaign. They come from the
    //! previous campaign state when there is one, otherwise from the scenario.
    std::vector<ScenarioMobile> state_mobiles;
    std::vector<GenArea> areas;
    std::vector<GenBase> bases;
    std::vector<GenMobile> mobiles;
    MissionDocument missions;
    MissionCounts counts;
    int aircraft = 0;
    std::array<int, 6> world_status{};  //!< written to CAMPAIGN.CG
    CampaignOutcome outcome;
};

CampaignOutcome evaluate_campaign(const GeneratedCampaign& campaign);




//! Which enemy airfield a strike package is assigned to. Airfield denial
//! spreads over at most three airfields and each carries at least two
//! packages, so nine NATO packages run 3+3+3 and the Russian five run 2+3.
std::size_t airfield_block(std::size_t package, int packages,
                           std::size_t airfields);

//! Number of convoys a base can support (A87). One convoy per eight ships of
//! supply stock, further capped by the number of escort types, never below one
//! and never above three.
int convoys_for_base(int supply, int escort_types);

//! Index into the ground-unit type table for an on-disk unit name, or -1.
int ground_type_index(const std::string& name);

//! Runs the generator. `previous` is the state read from `CAMPAIGN.CG`; it may
//! be null for a first campaign, in which case ownership comes from `scenario`.
bool generate_campaign(const Scenario& scenario, const Scenario* previous,
                       const std::vector<TargetSite>& table,
                       const GenSettings& settings, GeneratedCampaign* out,
                       std::string* error);

//! Advances the campaign clock by one 8-hour step: hour 0 -> 8 -> 16 -> next
//! day, minute cleared. `clock` is `WORLD_STATUS` in file order
//! (`day`, `hour`, `minute`, ...).
void advance_campaign_clock(std::array<int, 6>* clock);

//! Writes the regenerated `CAMPAIGN.CG` (areas, mobiles, pilots, allegiances).
bool write_campaign_file(const std::string& path, const Scenario& scenario,
                         const GeneratedCampaign& campaign, std::string* error);

}  // namespace ef
