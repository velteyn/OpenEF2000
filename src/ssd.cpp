// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 velteyn

#include "ssd.h"

#include <cstring>

namespace ef {
namespace {

constexpr std::size_t kRecord = 20;
constexpr std::size_t kNameLength = 8;
constexpr std::size_t kMinRun = 2;

bool printable_name(const std::uint8_t* p) {
    int letters = 0;
    for (std::size_t i = 0; i < kNameLength; ++i) {
        const std::uint8_t c = p[i];
        if (c == 0) return letters > 0;
        if (c < 0x20 || c > 0x7E) return false;
        ++letters;
    }
    return letters > 0;
}

std::int16_t read_i16(const std::uint8_t* p) {
    return static_cast<std::int16_t>(static_cast<std::uint16_t>(p[0]) |
                                     (static_cast<std::uint16_t>(p[1]) << 8));
}

}  // namespace

std::vector<SsLabel> parse_ssd_labels(std::span<const std::uint8_t> data) {
    // The target-element table is a run of 20-byte `TARGPOS` records. The
    // record header immediately before the run carries the element count the
    // generator uses (`site+0x2a = record[+2]`); for a port or town that count
    // is smaller than the number of records, because the trailing entries are
    // defence points the target loop never reads.
    // Prefer the explicit `TARGPOS` run: find the first record whose name is
    // `TARGPOS`, then read the header count immediately before it.
    for (std::size_t start = 0; start + kRecord <= data.size(); ++start) {
        if (std::memcmp(data.data() + start, "TARGPOS", 7) != 0) continue;
        if (start < 4) break;
        const std::uint16_t count =
            static_cast<std::uint16_t>(read_i16(data.data() + start - 2));
        std::vector<SsLabel> run;
        std::size_t p = start;
        while (p + kRecord <= data.size() &&
               std::memcmp(data.data() + p, "TARGPOS", 7) == 0) {
            const std::uint8_t* r = data.data() + p;
            SsLabel label;
            label.kind = static_cast<std::uint16_t>(read_i16(r + 10));
            label.x = read_i16(r + 12);
            label.y = read_i16(r + 16);
            label.z = read_i16(r + 18);
            run.push_back(label);
            p += kRecord;
        }
        if (count >= kMinRun && count <= run.size()) run.resize(count);
        return run;
    }

    std::vector<SsLabel> best;
    std::size_t best_start = 0;
    bool best_targpos = false;
    for (std::size_t start = 0; start + kRecord * kMinRun <= data.size(); ++start) {
        if (!printable_name(data.data() + start)) continue;
        if (!printable_name(data.data() + start + kRecord)) continue;
        std::vector<SsLabel> run;
        std::size_t p = start;
        while (p + kRecord <= data.size() && printable_name(data.data() + p)) {
            const std::uint8_t* r = data.data() + p;
            SsLabel label;
            label.kind = static_cast<std::uint16_t>(read_i16(r + 10));
            label.x = read_i16(r + 12);
            label.y = read_i16(r + 16);
            label.z = read_i16(r + 18);
            run.push_back(label);
            p += kRecord;
        }
        const bool targpos =
            start >= 4 && std::memcmp(data.data() + start, "TARGPOS", 7) == 0;
        // Prefer a `TARGPOS` run over an equally long generic run.
        if (run.size() > best.size() ||
            (run.size() == best.size() && targpos && !best_targpos)) {
            best = std::move(run);
            best_start = start;
            best_targpos = targpos;
        }
    }
    if (best_targpos && best_start >= 4) {
        const std::uint16_t count =
            static_cast<std::uint16_t>(read_i16(data.data() + best_start - 2));
        if (count >= kMinRun && count < best.size())
            best.resize(count);
    }
    return best;
}

void rotate_by_heading(int heading, int* x, int* y) {
    if (x == nullptr || y == nullptr) return;
    const int h = ((heading % 360) + 360) % 360;
    const int ox = *x, oy = *y;
    switch (h) {
        case 90:
            *x = oy;
            *y = -ox;
            break;
        case 180:
            *x = -ox;
            *y = -oy;
            break;
        case 270:
            *x = -oy;
            *y = ox;
            break;
        default:
            break;
    }
}

}  // namespace ef
