#include "fast_plan.hpp"

#include <algorithm>
#include <iterator>
#include <utility>

namespace dafree::detail {
namespace {

struct Group {
    FastVolume volume;
    std::vector<std::uint64_t> devices;
    bool eligible = true;
};

} // namespace

auto plan_fast_volumes(std::span<const FastCandidate> candidates) -> std::vector<FastVolume> {
    std::vector<Group> groups;
    for (std::size_t index = 0; index < candidates.size(); ++index) {
        const auto &candidate = candidates[index];
        auto group = std::ranges::find_if(groups, [&](const Group &other) {
            return !candidate.mount.empty() && candidate.mount == other.volume.mount;
        });
        if (group == groups.end()) {
            groups.push_back({{candidate.mount, {}}, {}, true});
            group = std::prev(groups.end());
        }
        group->volume.targets.push_back(index);
        group->devices.push_back(candidate.dev);
        group->eligible = group->eligible && candidate.eligible;
    }
    std::vector<FastVolume> result;
    for (std::size_t index = 0; index < groups.size(); ++index) {
        // A volume that is also mounted elsewhere would be read, and counted, twice.
        const bool shared = std::ranges::any_of(groups, [&](const Group &other) {
            return &other != &groups[index] &&
                   std::ranges::find_first_of(other.devices, groups[index].devices) !=
                       other.devices.end();
        });
        if (groups[index].eligible && !shared)
            result.push_back(std::move(groups[index].volume));
    }
    return result;
}

auto explain_normal_scan(std::span<const FastFailure> failures,
                         std::span<const std::string> other_targets, bool any_fast)
    -> std::vector<std::string> {
    struct Explanation {
        std::string reason, locations;
    };
    std::vector<Explanation> explanations;
    const auto add = [&](std::string_view reason, std::string_view location) {
        auto found = std::ranges::find(explanations, reason, &Explanation::reason);
        if (found == explanations.end())
            explanations.push_back({std::string(reason), std::string(location)});
        else
            found->locations.append(", ").append(location);
    };
    for (const auto &failure : failures)
        add(failure.reason, failure.mount);
    // Without any fast volume, the whole scan is an ordinary one and needs no explanation.
    if (any_fast)
        for (const auto &target : other_targets)
            add("fast mode covers only local NTFS volumes and folders directly below them", target);
    std::vector<std::string> result;
    result.reserve(explanations.size());
    const bool whole_scan = !any_fast && other_targets.empty() && explanations.size() == 1;
    for (auto &explanation : explanations)
        result.push_back(whole_scan ? std::move(explanation.reason)
                                    : explanation.locations + ": " + explanation.reason);
    return result;
}

} // namespace dafree::detail
