cmake_minimum_required(VERSION 3.20)
project(Xcal VERSION 0.2.0 LANGUAGES C)

set(XCAL_BACKEND "software" CACHE STRING "Reduction backend: software, custom1 or mmio")
set_property(CACHE XCAL_BACKEND PROPERTY STRINGS software custom1 mmio)
option(XCAL_BUILD_TOOLS "Build the file-based solve/verify command" ON)
option(XCAL_BUILD_TESTS "Build native API contract tests" OFF)
option(XCAL_BUILD_MP_EXAMPLES "Build the multiprecision C API examples" OFF)
option(XCAL_CACHE_NODES "Cache tanh-sinh nodes between estimate-mode calls" ON)
set(XCAL_MP_BITS "128;256;512" CACHE STRING "Precisions for multiprecision C examples")
if(NOT XCAL_BACKEND MATCHES "^(software|custom1|mmio)$")
  message(FATAL_ERROR "XCAL_BACKEND must be software, custom1 or mmio")
endif()
if(NOT XCAL_BACKEND STREQUAL "software" AND NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "riscv32")
  message(FATAL_ERROR "Hardware backends require the RV32 target; use cmake/rv32.cmake")
endif()
if(NOT CMAKE_C_COMPILER_ID MATCHES "^(GNU|Clang)$")
  message(FATAL_ERROR "Xcal currently requires GCC or Clang with IEEE binary64 support")
endif()

set(MUSL ${CMAKE_CURRENT_SOURCE_DIR}/vendor/musl-1.2.5)
file(GLOB MATH_SOURCES CONFIGURE_DEPENDS ${MUSL}/src/*.c)
add_library(xcal_math OBJECT ${MATH_SOURCES} ${MUSL}/adapter/compositions.c)
target_include_directories(xcal_math PRIVATE ${MUSL}/adapter ${MUSL}/internal ${MUSL}/src include)
target_compile_options(xcal_math PRIVATE -include ${MUSL}/adapter/rename.h -fno-math-errno)

# The same installed archive contains both binary64 and arbitrary-precision
# calculus. Static linking only extracts the operations used by the caller.
# Preserve the pinned upstream file and generate its portability fixes.
set(LIBBF ${CMAKE_CURRENT_SOURCE_DIR}/vendor/libbf-2025-06-03)
file(READ ${LIBBF}/libbf.c LIBBF_SOURCE)
string(REPLACE "return bf_get_int32(pres, a, flags);"
  "int value; int status = bf_get_int32(&value, a, flags); *pres = value; return status;"
  LIBBF_SOURCE "${LIBBF_SOURCE}")
# Zero, infinity and NaN have no limbs. C forbids null memcpy arguments even
# when its length is zero; keep bf_set's value semantics without that call.
set(COPY_LIMBS "    memcpy(r->tab, a->tab, a->len * sizeof(limb_t));")
string(FIND "${LIBBF_SOURCE}" "${COPY_LIMBS}" COPY_LIMBS_OFFSET)
if(COPY_LIMBS_OFFSET EQUAL -1)
  message(FATAL_ERROR "Pinned libbf empty-value copy no longer matches")
endif()
string(REPLACE "${COPY_LIMBS}" "    if (a->len)\n    ${COPY_LIMBS}"
  LIBBF_SOURCE "${LIBBF_SOURCE}")
# The parser writes its first digit limb immediately after allocation. Route
# allocation failure through its existing cleanup instead of dereferencing NULL.
set(PARSE_ALLOC "    bf_resize(a, 1);\n    pos = 0;")
string(FIND "${LIBBF_SOURCE}" "${PARSE_ALLOC}" PARSE_ALLOC_OFFSET)
if(PARSE_ALLOC_OFFSET EQUAL -1)
  message(FATAL_ERROR "Pinned libbf parser allocation no longer matches")
endif()
string(REPLACE "${PARSE_ALLOC}" "    if (bf_resize(a, 1))\n        goto mem_error;\n    pos = 0;"
  LIBBF_SOURCE "${LIBBF_SOURCE}")
# Upstream's AVX2 NTT uses 50-bit moduli and requires 64-bit limbs. Host
# compilers may enable AVX2 by default, but Xcal's shared ABI uses 32-bit limbs.
# Keep the host ISA enabled; select the integer NTT matching the actual limb ABI.
string(REPLACE "#ifdef __AVX2__" "#if defined(__AVX2__) && LIMB_BITS == 64"
  LIBBF_SOURCE "${LIBBF_SOURCE}")
string(REPLACE "#if defined(__AVX2__)\n" "#if defined(__AVX2__) && LIMB_BITS == 64\n"
  LIBBF_SOURCE "${LIBBF_SOURCE}")
set(MUL_ENTRY "    result[op1_size] = mp_mul1(result, op1, op1_size, op2[0], 0);")
string(FIND "${LIBBF_SOURCE}" "${MUL_ENTRY}" MUL_ENTRY_OFFSET)
if(MUL_ENTRY_OFFSET EQUAL -1)
  message(FATAL_ERROR "Pinned libbf multiplication hook no longer matches")
endif()
set(MUL_DISPATCH "    if (op1 == op2 && op1_size == op2_size && op1_size >= 8) { xc_limb_square(result, op1, op1_size); return; }\n")
string(PREPEND LIBBF_SOURCE "#include \"xc_limb_square.h\"\n")
if(NOT XCAL_BACKEND STREQUAL "software")
  string(PREPEND MUL_DISPATCH
    "    if (xc_mp_acc_multiply(result, op1, op1_size, op2, op2_size)) return;\n")
  string(PREPEND LIBBF_SOURCE "#include \"xc_mp_acc.h\"\n")
endif()
string(REPLACE "${MUL_ENTRY}" "${MUL_DISPATCH}${MUL_ENTRY}" LIBBF_SOURCE "${LIBBF_SOURCE}")
file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/libbf_portable.c "${LIBBF_SOURCE}")
set(XCAL_MP_SOURCES src/xc_mp.c src/xc_expression.c src/xc_interval.c
                    src/xc_taylor.c src/xc_enclosure.c src/xc_special_interval.c
                    src/xc_tail.c src/xc_gauss.c src/xc_analytic.c src/xc_elementary.c)
set_source_files_properties(${XCAL_MP_SOURCES} src/xc_mp_acc.c PROPERTIES
                           COMPILE_OPTIONS "-Wall;-Wextra;-Werror")
add_library(xcal_mp OBJECT ${CMAKE_CURRENT_BINARY_DIR}/libbf_portable.c
                          ${LIBBF}/cutils.c ${XCAL_MP_SOURCES})
target_include_directories(xcal_mp PRIVATE ${LIBBF} include src)
target_compile_options(xcal_mp PRIVATE -include ${CMAKE_CURRENT_SOURCE_DIR}/include/xc_mp.h)
if(NOT XCAL_CACHE_NODES)
  target_compile_definitions(xcal_mp PRIVATE XC_MP_CACHE_NODES=0)
endif()
if(NOT XCAL_BACKEND STREQUAL "software")
  target_sources(xcal_mp PRIVATE src/xc_mp_acc.c)
  if(XCAL_BACKEND STREQUAL "mmio")
    target_compile_definitions(xcal_mp PRIVATE XCAL_MP_ACC_MMIO=1)
  else()
    target_compile_definitions(xcal_mp PRIVATE XCAL_DOT_NATIVE=1)
  endif()
endif()

add_library(xcal STATIC src/xc_acc.c src/xc_sparse.c src/xc_verify.c src/xc_verify_adaptive.c src/xc_vector.c
                       src/xcalculus.c src/xcal_ref.c $<TARGET_OBJECTS:xcal_math>
                       $<TARGET_OBJECTS:xcal_mp>)
add_library(Xcal::xcal ALIAS xcal)
# The adaptive verifier uses FMA. RV32IMFD emits fmadd.d; RV32IM links the
# target's software libm. Both execute on RISC-V, with no host arithmetic call.
target_link_libraries(xcal PUBLIC m)
target_include_directories(xcal PUBLIC $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
                                      $<BUILD_INTERFACE:${LIBBF}>
                                      $<INSTALL_INTERFACE:include/xcal>)
if(XCAL_BACKEND STREQUAL "custom1")
  target_compile_definitions(xcal PUBLIC XCAL_DOT_NATIVE=1)
elseif(XCAL_BACKEND STREQUAL "mmio")
  target_sources(xcal PRIVATE src/xc_acc_mmio.c src/xc_mmio_backend.c)
  target_compile_definitions(xcal PRIVATE XCAL_DOT_MMIO=1)
  set_source_files_properties(src/xc_acc.c PROPERTIES COMPILE_DEFINITIONS
     "xc_dot64=xc_dot64_software_backend;xc_sum64=xc_sum64_software_backend")
endif()
foreach(target xcal xcal_math xcal_mp)
  set_target_properties(${target} PROPERTIES C_STANDARD 11 C_STANDARD_REQUIRED YES)
  # Bare-metal RV32 executables are statically located; GOT indirection adds
  # loads without providing relocation or sharing to these applications.
  if(CMAKE_SYSTEM_PROCESSOR STREQUAL "riscv32")
    set_target_properties(${target} PROPERTIES POSITION_INDEPENDENT_CODE OFF)
  else()
    set_target_properties(${target} PROPERTIES POSITION_INDEPENDENT_CODE ON)
  endif()
  target_compile_options(${target} PRIVATE -ffreestanding -fno-builtin -fno-fast-math
                         -ffp-contract=off -fexcess-precision=standard -ffunction-sections -fdata-sections)
endforeach()
target_compile_options(xcal PRIVATE -Wall -Wextra -Werror)

if(CMAKE_SYSTEM_NAME STREQUAL "Generic")
  enable_language(ASM)
endif()
function(xcal_add_program target)
  add_executable(${target} ${ARGN})
  target_link_libraries(${target} PRIVATE Xcal::xcal)
  target_compile_options(${target} PRIVATE -Wall -Wextra -Werror -ffp-contract=off -fno-fast-math)
  if(CMAKE_SYSTEM_NAME STREQUAL "Generic")
    target_sources(${target} PRIVATE integrations/rv32emu/start.S integrations/rv32emu/syscalls.c)
    target_link_options(${target} PRIVATE -nostartfiles -Wl,--gc-sections
      -T${CMAKE_CURRENT_SOURCE_DIR}/integrations/rv32emu/linker.ld)
    set_property(TARGET ${target} APPEND PROPERTY LINK_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/integrations/rv32emu/linker.ld)
    set_target_properties(${target} PROPERTIES SUFFIX ".elf")
  endif()
endfunction()
if(XCAL_BUILD_TOOLS)
  xcal_add_program(xcal-tool examples/xcal_tool.c examples/calculus_command.c)
  xcal_add_program(heat-pipeline examples/heat_pipeline.c)
  set_target_properties(xcal-tool PROPERTIES OUTPUT_NAME xcal)
endif()
if(XCAL_BUILD_MP_EXAMPLES)
  foreach(bits IN LISTS XCAL_MP_BITS)
    if(NOT bits MATCHES "^[0-9]+$" OR bits LESS 32 OR bits GREATER 1000000)
      message(FATAL_ERROR "XCAL_MP_BITS entries must be integers from 32 to 1000000")
    endif()
    xcal_add_program(mp_demo_${bits} examples/mp_demo.c)
    target_compile_definitions(mp_demo_${bits} PRIVATE XC_MP_BITS=${bits})
    if(CMAKE_SYSTEM_NAME STREQUAL "Generic")
      xcal_add_program(mp_kernel_${bits} examples/mp_kernel.c)
      target_compile_definitions(mp_kernel_${bits} PRIVATE XC_MP_BITS=${bits})
    endif()
  endforeach()
  xcal_add_program(enclosed-example examples/enclosed_client.c)
endif()
if(XCAL_BUILD_TESTS)
  enable_testing()
  xcal_add_program(test-calculus-contract tests/test_calculus_contract.c)
  xcal_add_program(test-enclosure-contract tests/test_enclosure_contract.c)
  xcal_add_program(test-elementary-contract tests/test_elementary_contract.c)
  xcal_add_program(test-certified-contract tests/test_certified.c)
  target_compile_options(test-certified-contract PRIVATE -UNDEBUG)
  target_include_directories(test-elementary-contract PRIVATE src)
  if(NOT CMAKE_CROSSCOMPILING)
    add_test(NAME calculus-contract COMMAND test-calculus-contract)
    add_test(NAME enclosure-contract COMMAND test-enclosure-contract)
    add_test(NAME elementary-contract COMMAND test-elementary-contract)
    add_test(NAME certified-contract COMMAND test-certified-contract)
    set_tests_properties(calculus-contract enclosure-contract elementary-contract certified-contract
                         PROPERTIES TIMEOUT 300)
  endif()
endif()

include(GNUInstallDirs)
install(TARGETS xcal EXPORT XcalTargets ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
install(FILES include/xcal.h include/xc_acc.h include/xc_math.h include/xcalculus.h
              include/xc_vector.h include/xc_sparse.h include/xc_verify.h include/xc_verify_adaptive.h
              include/xc_mp.h include/xc_expression.h include/xc_enclosure.h ${LIBBF}/libbf.h
        DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/xcal)
if(XCAL_BACKEND STREQUAL "mmio")
  install(FILES include/xc_acc_mmio.h DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/xcal)
endif()
install(EXPORT XcalTargets NAMESPACE Xcal:: DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/Xcal)
file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/XcalConfig.cmake "include(\"\${CMAKE_CURRENT_LIST_DIR}/XcalTargets.cmake\")\n")
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/XcalConfig.cmake DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/Xcal)
if(XCAL_BUILD_TOOLS)
  install(TARGETS xcal-tool RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
endif()
