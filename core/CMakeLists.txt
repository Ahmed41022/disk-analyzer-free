add_library(dafree_core STATIC src/version.cpp src/units.cpp src/model/aggregate.cpp src/model/builder.cpp
                                src/model/intern.cpp src/model/names.cpp src/model/segvector.cpp
                                src/model/tree.cpp src/model/replace.cpp)
target_sources(dafree_core PRIVATE src/scan/local_backend.cpp src/scan/mock_backend.cpp)
target_sources(dafree_core PRIVATE src/platform/common/volume.cpp)
target_sources(dafree_core PRIVATE src/scan/exclude.cpp src/scan/glob.cpp)
target_sources(dafree_core PRIVATE src/scan/engine.cpp src/scan/fast_plan.cpp
                                  src/scan/owner_resolve.cpp)
target_sources(dafree_core PRIVATE src/view/tree_view.cpp src/view/sort.cpp
                                  src/view/filter.cpp src/view/natural_compare.cpp)
target_sources(dafree_core PRIVATE src/viz/squarify.cpp src/viz/cushion.cpp src/viz/hit_test.cpp)

target_sources(dafree_core PRIVATE src/mft/record.cpp src/mft/fixup.cpp src/mft/attr.cpp
                                  src/mft/runlist.cpp src/mft/index.cpp src/mft/build_tree.cpp)
target_sources(dafree_core PRIVATE src/platform/windows/longpath.cpp
                                  src/platform/windows/quote_args.cpp)
target_sources(dafree_core PRIVATE src/io/json.cpp src/io/csv.cpp src/io/snapshot.cpp src/io/crc32c.cpp
                                  src/platform/common/snapshot_file.cpp)
target_sources(dafree_core PRIVATE src/analysis/top.cpp src/analysis/ext_stats.cpp
                                   src/analysis/ext_categories.cpp src/analysis/age.cpp
                                   src/analysis/chart.cpp src/analysis/find.cpp
                                   src/analysis/empty.cpp src/analysis/diff.cpp)
target_sources(dafree_core PRIVATE src/analysis/dupes/pipeline.cpp src/analysis/dupes/hashers.cpp
                                   src/analysis/dupes/sha256.cpp src/analysis/dupes/reader.cpp)
target_include_directories(dafree_core PUBLIC include)
target_compile_features(dafree_core PUBLIC cxx_std_20)
find_package(Threads REQUIRED)
target_link_libraries(dafree_core PUBLIC Threads::Threads)
target_link_libraries(dafree_core PRIVATE tsl::robin_map)
target_link_libraries(dafree_core PRIVATE pcre2-8-static libzstd_static BLAKE3::blake3 xxHash::xxhash)
set_target_properties(dafree_core PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_compile_definitions(dafree_core PUBLIC DAFREE_VERSION="${DAFREE_VERSION}")
dafree_enable_warnings(dafree_core)

if(MINGW AND CMAKE_CXX_COMPILER_ID STREQUAL "GNU" AND CMAKE_CXX_COMPILER_VERSION VERSION_EQUAL "15.1.0")
  target_sources(dafree_core PRIVATE src/platform/windows/tree_mutex.cpp)
  target_compile_definitions(dafree_core PUBLIC DAFREE_MINGW_SRWLOCK=1)
endif()

if(UNIX)
  target_sources(dafree_core PRIVATE src/platform/posix/read_dir.cpp
                                    src/platform/posix/capture.cpp
                                    src/platform/posix/remove_tree.cpp
                                    src/platform/posix/move.cpp
                                    src/platform/posix/move_copy.cpp
                                    src/platform/posix/action_workspace.cpp
                                    src/platform/posix/trash.cpp
                                    src/platform/posix/content_reader.cpp
                                    src/platform/posix/stat.cpp
                                    src/platform/posix/owner.cpp
                                    src/platform/posix/elevation.cpp)
  if(APPLE)
    target_sources(dafree_core PRIVATE src/platform/macos/getattrlistbulk.cpp
                                      src/platform/macos/volume_macos.cpp)
  else()
    target_sources(dafree_core PRIVATE src/platform/linux/statx.cpp
                                      src/platform/linux/volume_linux.cpp)
  endif()
endif()

if(WIN32)
  target_sources(dafree_core PRIVATE src/platform/windows/read_dir_win.cpp
                                    src/platform/windows/capture.cpp
                                    src/platform/windows/remove_tree_win.cpp
                                    src/platform/windows/move_win.cpp
                                    src/platform/windows/move_copy_win.cpp
                                    src/platform/windows/trash_win.cpp
                                    src/platform/windows/content_reader_win.cpp
                                    src/platform/windows/fileid.cpp
                                    src/platform/windows/peak_rss.cpp
                                    src/platform/windows/volume_win.cpp
                                    src/platform/windows/elevation_win.cpp
                                    src/platform/windows/mft_reader.cpp
                                    src/platform/windows/sid_owner.cpp
                                    src/platform/windows/properties_win.cpp
                                    src/scan/mft_driver.cpp)
  target_link_libraries(dafree_core PRIVATE advapi32 ole32 shell32 Psapi)
endif()

if(DAFREE_BUILD_TESTS)
  add_executable(dafree_core_tests tests/test_smoke.cpp tests/test_names.cpp tests/test_analysis.cpp
                                     tests/test_chart.cpp
                                     tests/test_memory.cpp src/testing/counting_alloc.cpp
                                     tests/test_aggregate.cpp tests/test_segvector.cpp
                                     tests/test_tree.cpp tests/test_units.cpp tests/test_longpath.cpp
                                     tests/test_statx_compat.cpp
                                     tests/test_mft_record.cpp
                                     tests/test_mft_attr.cpp
                                     tests/test_runlist.cpp
                                     tests/test_mft_build.cpp
                                     tests/test_elevation.cpp
                                     tests/test_json.cpp
                                     tests/test_csv.cpp
                                     tests/test_snapshot.cpp
                                     tests/test_empty.cpp tests/test_diff.cpp tests/test_dupes.cpp
                                     tests/test_remove_tree.cpp
                                     tests/test_view.cpp
                                     tests/test_treemap.cpp
                                     tests/test_backends.cpp tests/test_exclude.cpp tests/test_engine.cpp)
  target_link_libraries(dafree_core_tests PRIVATE doctest::doctest_with_main dafree_core BLAKE3::blake3 xxHash::xxhash)
  if(MINGW)
    # Allocation replacements must also cover allocations made inside the C++ runtime.
    target_link_options(dafree_core_tests PRIVATE -static -static-libgcc -static-libstdc++)
  endif()
  if(CMAKE_CXX_COMPILER_ID MATCHES "Clang" AND DAFREE_SANITIZE STREQUAL "thread"
     AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    # Dynamic TSan permits the executable's counting new/delete replacements to interpose.
    execute_process(COMMAND "${CMAKE_CXX_COMPILER}" -print-runtime-dir
                    OUTPUT_VARIABLE _dafree_sanitizer_runtime OUTPUT_STRIP_TRAILING_WHITESPACE
                    COMMAND_ERROR_IS_FATAL ANY)
    target_link_options(dafree_core_tests PRIVATE -shared-libsan)
    set_property(TARGET dafree_core_tests APPEND PROPERTY BUILD_RPATH "${_dafree_sanitizer_runtime}")
  endif()
  if(UNIX)
    target_sources(dafree_core_tests PRIVATE tests/test_posix_enum.cpp)
  endif()
  if(WIN32)
    target_sources(dafree_core_tests PRIVATE tests/test_windows_enum.cpp)
    # Explicitly invoked helper for capturing only its own temporary fixture record.
    add_executable(dafree_capture_mft tests/capture_mft.cpp)
    target_link_libraries(dafree_capture_mft PRIVATE dafree_core)
    target_compile_features(dafree_capture_mft PRIVATE cxx_std_20)
    if(MINGW)
      target_link_options(dafree_capture_mft PRIVATE -municode)
    endif()
    dafree_enable_warnings(dafree_capture_mft)
  endif()
  target_compile_features(dafree_core_tests PRIVATE cxx_std_20)
  target_compile_definitions(dafree_core_tests PRIVATE DAFREE_SOURCE_DIR="${PROJECT_SOURCE_DIR}")
  dafree_enable_warnings(dafree_core_tests)
  add_test(NAME dafree_core_tests COMMAND dafree_core_tests
           --test-case-exclude=test_json_streaming_constant_memory)
  add_test(NAME test_json_streaming_constant_memory
           COMMAND "${Python_EXECUTABLE}"
                   "${PROJECT_SOURCE_DIR}/tests/native/json_streaming.py"
                   "$<TARGET_FILE:dafree_core_tests>")
endif()

if(DAFREE_BUILD_BENCH)
  add_subdirectory(bench)
endif()

if(DAFREE_BUILD_FUZZ)
  if(NOT CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    message(FATAL_ERROR "Fuzz targets require Clang and libFuzzer")
  endif()
  # Instrument the complete tree-builder call graph, including model/exclusion code.
  target_compile_options(dafree_core PRIVATE -fsanitize=fuzzer-no-link,address,undefined
                                             -fno-omit-frame-pointer)
  target_link_options(dafree_core INTERFACE -fsanitize=fuzzer-no-link,address,undefined)
  add_executable(fuzz_glob fuzz/fuzz_glob.cpp src/scan/glob.cpp)
  target_include_directories(fuzz_glob PRIVATE include)
  target_compile_features(fuzz_glob PRIVATE cxx_std_20)
  dafree_enable_warnings(fuzz_glob)
  target_compile_options(fuzz_glob PRIVATE -fsanitize=fuzzer,address,undefined -fno-omit-frame-pointer)
  target_link_options(fuzz_glob PRIVATE -fsanitize=fuzzer,address,undefined)

  add_executable(fuzz_runlist fuzz/fuzz_runlist.cpp src/mft/runlist.cpp)
  target_include_directories(fuzz_runlist PRIVATE include)
  target_compile_features(fuzz_runlist PRIVATE cxx_std_20)
  dafree_enable_warnings(fuzz_runlist)
  target_compile_options(fuzz_runlist PRIVATE -fsanitize=fuzzer,address,undefined
                                              -fno-omit-frame-pointer)
  target_link_options(fuzz_runlist PRIVATE -fsanitize=fuzzer,address,undefined)

  add_executable(fuzz_mft_record fuzz/fuzz_mft_record.cpp)
  target_link_libraries(fuzz_mft_record PRIVATE dafree_core)
  dafree_enable_warnings(fuzz_mft_record)
  target_compile_options(fuzz_mft_record PRIVATE -fsanitize=fuzzer,address,undefined
                                                -fno-omit-frame-pointer)
  target_link_options(fuzz_mft_record PRIVATE -fsanitize=fuzzer,address,undefined)
  add_executable(fuzz_snapshot_reader fuzz/fuzz_snapshot_reader.cpp)
  target_link_libraries(fuzz_snapshot_reader PRIVATE dafree_core)
  dafree_enable_warnings(fuzz_snapshot_reader)
  target_compile_options(fuzz_snapshot_reader PRIVATE -fsanitize=fuzzer,address,undefined
                                                      -fno-omit-frame-pointer)
  target_link_options(fuzz_snapshot_reader PRIVATE -fsanitize=fuzzer,address,undefined)
endif()
