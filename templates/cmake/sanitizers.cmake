# ------------------------------------------------------------------------------
# Template: replace pomac with the name of the project. Included by CMakeLists.txt after
# additional_build_types.cmake of project_utils, with, before the dependencies,
#   if(${PROJECT_NAME}_ENABLE_SANITIZERS) pomac_enable_sanitizers() endif()
# and, at the end of test/CMakeLists.txt,
#   if(${PROJECT_NAME}_ENABLE_SANITIZERS) pomac_set_sanitizer_test_environment() endif()
# ------------------------------------------------------------------------------
# AddressSanitizer and UndefinedBehaviorSanitizer (pomac_ENABLE_SANITIZERS)
# ------------------------------------------------------------------------------
# A build that stops at the first out-of-bounds access, use after free or undefined operation:
#
#   cmake -S . -B build-sanitize -DCMAKE_BUILD_TYPE=Debug \
#         -Dpomac_ENABLE_TESTS=ON -Dpomac_ENABLE_SANITIZERS=ON
#   cmake --build build-sanitize -j
#   source build-sanitize/source.sh && ctest --test-dir build-sanitize -R "doctest|pytest"
#
# ctest gives each test the environment it needs. The developer guide says how to run a script.
# ------------------------------------------------------------------------------
option(${PROJECT_NAME}_ENABLE_SANITIZERS
       "Stop the tests at memory errors and undefined behaviour (GCC or clang, Debug)" OFF)

# Flags of every target defined after the call: call it before adding the dependencies built from
#   source, which are then instrumented too.
function(pomac_enable_sanitizers)
  enable_sanitizers() # project_utils: -fsanitize=address,undefined -fno-omit-frame-pointer
  # -O1: the level the GCC and clang manuals suggest; the stack traces stay exact enough
  add_compile_options(-O1)
  # bounds checks of operator[] and of the iterators in libstdc++ (std::vector, std::span...)
  add_compile_definitions(_GLIBCXX_ASSERTIONS)
endfunction()

# Environment of the tests of the current directory: call it after the last add_test().
#   - a UBSan error stops the program, as an ASan one does (it only prints a message by default);
#   - the python executable is not instrumented, so ASan must be loaded before it, and libstdc++
#     with it: ASan looks up __cxa_throw at startup, and aborts at the first C++ exception if
#     it did not find it;
#   - leaks are looked for in the C++ tests only: Python itself never frees some of its memory.
function(pomac_set_sanitizer_test_environment)
  set(preload "")
  foreach(lib IN ITEMS asan stdc++)
    execute_process(COMMAND ${CMAKE_CXX_COMPILER} -print-file-name=lib${lib}.so
                    OUTPUT_VARIABLE path OUTPUT_STRIP_TRAILING_WHITESPACE)
    file(REAL_PATH "${path}" path)
    list(APPEND preload "${path}")
  endforeach()
  string(JOIN ":" preload ${preload})
  set(common "UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1")
  get_property(tests DIRECTORY PROPERTY TESTS)
  foreach(test IN LISTS tests)
    if(test MATCHES "_doctest_")
      set(environment "ASAN_OPTIONS=detect_leaks=1" "${common}")
    else()
      set(environment "ASAN_OPTIONS=detect_leaks=0" "${common}" "LD_PRELOAD=${preload}")
    endif()
    set_tests_properties(${test} PROPERTIES ENVIRONMENT "${environment}" TIMEOUT 3000)
  endforeach()
endfunction()
