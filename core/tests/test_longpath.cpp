#include "../src/platform/common/volume_magic.hpp"
#include "dafree/platform.hpp"

#include <doctest/doctest.h>
#include <stdexcept>

TEST_CASE("verbatim_conversion_table") {
    using dafree::platform::to_verbatim;
    CHECK(to_verbatim("C:\\x") == "\\\\?\\C:\\x");
    CHECK(to_verbatim("C:/x/y") == "\\\\?\\C:\\x\\y");
    CHECK(to_verbatim("\\\\srv\\sh\\x") == "\\\\?\\UNC\\srv\\sh\\x");
    CHECK(to_verbatim("\\\\?\\C:\\x") == "\\\\?\\C:\\x");
    CHECK(to_verbatim("\\\\?\\UNC\\srv\\sh\\x") == "\\\\?\\UNC\\srv\\sh\\x");
    CHECK_THROWS_AS(to_verbatim("relative"), std::invalid_argument);
    CHECK_THROWS_AS(to_verbatim("C:relative"), std::invalid_argument);
    CHECK_THROWS_AS(to_verbatim("\\root-relative"), std::invalid_argument);
    CHECK_THROWS_AS(to_verbatim("\\\\server"), std::invalid_argument);
    CHECK_THROWS_AS(to_verbatim("\\\\.\\device"), std::invalid_argument);
}

TEST_CASE("network_fs_detection_table") {
    using dafree::platform::is_network_fs;
    CHECK(is_network_fs("nfs"));
    CHECK(is_network_fs("nfs4"));
    CHECK(is_network_fs("cifs"));
    CHECK(is_network_fs("smb3"));
    CHECK(is_network_fs("smbfs"));
    CHECK(is_network_fs("afpfs"));
    CHECK(is_network_fs("webdav"));
    CHECK(is_network_fs("fuse.sshfs"));
    CHECK(is_network_fs("", 0x6969));
    CHECK(is_network_fs("", 0x517b));
    CHECK(is_network_fs("", 0xff534d42));
    CHECK(is_network_fs("", 0xfe534d42));
    CHECK_FALSE(is_network_fs("ext4", 0xef53));
    CHECK_FALSE(is_network_fs("fuse", 0x65735546));
    CHECK_FALSE(is_network_fs("fuse.local"));
    CHECK_FALSE(is_network_fs(""));
}

TEST_CASE("smb_magic_detection_without_mount_info") {
    using dafree::platform::detail::is_smb_magic;
    CHECK(is_smb_magic(0x517b));
    CHECK(is_smb_magic(0xff534d42));
    CHECK(is_smb_magic(0xfe534d42));
    CHECK_FALSE(is_smb_magic(0));
    CHECK_FALSE(is_smb_magic(0x6969));
    CHECK_FALSE(is_smb_magic(0xef53));
}

TEST_CASE("test_unc_verbatim_conversion") {
    using dafree::platform::to_verbatim;
    CHECK(to_verbatim(R"(\\server\share)") == R"(\\?\UNC\server\share)");
    CHECK(to_verbatim(R"(\\server\share\)") == R"(\\?\UNC\server\share\)");
    CHECK(to_verbatim("//server/share/a b") == R"(\\?\UNC\server\share\a b)");
    CHECK(to_verbatim(R"(\\?\UNC\server\share\a)") == R"(\\?\UNC\server\share\a)");
    CHECK_THROWS_AS(to_verbatim(R"(\\server\)"), std::invalid_argument);
    CHECK_THROWS_AS(to_verbatim(R"(\\server\\share)"), std::invalid_argument);
}
