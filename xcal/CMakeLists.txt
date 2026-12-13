cmake_minimum_required(VERSION 3.20)
project(Xcal VERSION 0.2.0 LANGUAGES C)

set(XCAL_BACKEND "software" CACHE STRING "Reduction backend: software, custom1 or mmio")
set_property(CACHE XCAL_BACKEND PROPERTY STRINGS software custom1 mmio)
set(XCAL_PLATFORM "mycpu" CACHE STRING "Bare-metal runtime: mycpu or rv32emu")
set_property(CACHE XCAL_PLATFORM PROPERTY STRINGS mycpu rv32emu)
if(NOT XCAL_PLATFORM MATCHES "^(mycpu|rv32emu)$")
  message(FATAL_ERROR "XCAL_PLATFORM must be mycpu or rv32emu")
endif()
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
# GNU ar and LLVM ar both support deterministic member headers. Rebuilding an
# unchanged object must not change the archive merely because time has passed.
set(CMAKE_C_ARCHIVE_CREATE "<CMAKE_AR> qcD <TARGET> <LINK_FLAGS> <OBJECTS>")
set(CMAKE_C_ARCHIVE_APPEND "<CMAKE_AR> qD <TARGET> <LINK_FLAGS> <OBJECTS>")
set(CMAKE_C_ARCHIVE_FINISH "<CMAKE_RANLIB> -D <TARGET>")

set(MUSL ${CMAKE_CURRENT_SOURCE_DIR}/vendor/musl-1.2.5)
file(GLOB MATH_SOURCES CONFIGURE_DEPENDS ${MUSL}/src/*.c)
add_library(xcal_math OBJECT ${MATH_SOURCES} ${MUSL}/adapter/compositions.c)
target_include_directories(xcal_math PRIVATE ${MUSL}/adapter ${MUSL}/internal ${MUSL}/src include)
target_compile_options(xcal_math PRIVATE -include ${MUSL}/adapter/rename.h -fno-math-errno)

# The same installed archive contains both binary64 and arbitrary-precision
# calculus. Static linking only extracts the operations used by the caller.
include(cmake/libbf.cmake)
set(XCAL_MP_SOURCES
  src/calculus/xc_mp.c
  src/calculus/xc_expression.c
  src/calculus/xc_interval.c
  src/calculus/xc_point.c
  src/calculus/xc_taylor.c
  src/calculus/xc_enclosure.c
  src/calculus/xc_special_interval.c
  src/calculus/xc_tail.c
  src/calculus/xc_trig_integral.c
  src/calculus/xc_gauss.c
  src/calculus/xc_analytic.c
  src/calculus/xc_elementary.c
  src/calculus/xc_fixed.c
)
set_source_files_properties(${XCAL_MP_SOURCES} src/reduction/xc_mp_acc.c PROPERTIES
                           COMPILE_OPTIONS "-Wall;-Wextra;-Werror")
add_library(xcal_mp OBJECT ${CMAKE_CURRENT_BINARY_DIR}/libbf_portable.c
                          ${LIBBF}/cutils.c ${XCAL_MP_SOURCES})
target_include_directories(xcal_mp PRIVATE ${LIBBF} include src/internal)
target_compile_options(xcal_mp PRIVATE -include ${CMAKE_CURRENT_SOURCE_DIR}/include/xc_mp.h)
if(NOT XCAL_CACHE_NODES)
  target_compile_definitions(xcal_mp PRIVATE XC_MP_CACHE_NODES=0)
endif()
if(NOT XCAL_BACKEND STREQUAL "software")
  target_sources(xcal_mp PRIVATE src/reduction/xc_mp_acc.c)
  if(XCAL_BACKEND STREQUAL "mmio")
    target_compile_definitions(xcal_mp PRIVATE XCAL_MP_ACC_MMIO=1)
  else()
    target_compile_definitions(xcal_mp PRIVATE XCAL_DOT_NATIVE=1)
  endif()
endif()

add_library(xcal STATIC src/reduction/xc_acc.c src/linalg/xc_sparse.c src/linalg/xc_verify.c src/linalg/xc_verify_adaptive.c src/binary64/xc_vector.c
                       src/binary64/xcalculus.c $<TARGET_OBJECTS:xcal_math>
                       $<TARGET_OBJECTS:xcal_mp>)
add_library(Xcal::xcal ALIAS xcal)
target_include_directories(xcal PRIVATE src/internal)
# RV32IM uses pinned xc_fma; an RV32 target with D can use hardware FMA.
# libm supplies the C runtime's remaining scalar math dependencies.
target_link_libraries(xcal PUBLIC m)
target_include_directories(xcal PUBLIC $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
                                      $<BUILD_INTERFACE:${LIBBF}>
                                      $<INSTALL_INTERFACE:include/xcal>)
if(XCAL_BACKEND STREQUAL "custom1")
  target_compile_definitions(xcal PUBLIC XCAL_DOT_NATIVE=1)
elseif(XCAL_BACKEND STREQUAL "mmio")
  target_sources(xcal PRIVATE src/reduction/xc_acc_mmio.c src/reduction/xc_mmio_backend.c)
  target_compile_definitions(xcal PRIVATE XCAL_DOT_MMIO=1)
  set_source_files_properties(src/reduction/xc_acc.c PROPERTIES COMPILE_DEFINITIONS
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
    target_sources(${target} PRIVATE integrations/${XCAL_PLATFORM}/start.S integrations/rv32emu/syscalls.c)
    target_link_options(${target} PRIVATE -nostartfiles -Wl,--gc-sections
      -T${CMAKE_CURRENT_SOURCE_DIR}/integrations/${XCAL_PLATFORM}/linker.ld)
    set_property(TARGET ${target} APPEND PROPERTY LINK_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/integrations/${XCAL_PLATFORM}/linker.ld)
    set_target_properties(${target} PROPERTIES SUFFIX ".elf")
  endif()
endfunction()
if(XCAL_BUILD_TOOLS)
  xcal_add_program(xcal-tool examples/xcal_tool.c examples/calculus_command.c)
  xcal_add_program(heat-pipeline examples/heat_pipeline.c)
  xcal_add_program(split-integral examples/split_integral.c)
  xcal_add_program(piecewise-integral examples/piecewise_integral.c)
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
  function(xcal_add_contract name source)
    xcal_add_program(test-${name}-contract tests/${source})
    if(NOT CMAKE_CROSSCOMPILING)
      add_test(NAME ${name}-contract COMMAND test-${name}-contract)
      set_tests_properties(${name}-contract PROPERTIES TIMEOUT 300)
    endif()
  endfunction()

  xcal_add_contract(calculus test_calculus_contract.c)
  xcal_add_contract(enclosure test_enclosure_contract.c)
  xcal_add_contract(point test_point_contract.c)
  xcal_add_contract(elementary test_elementary_contract.c)
  xcal_add_contract(certified test_certified.c)
  xcal_add_contract(review test_review_contract.c)
  target_compile_options(test-certified-contract PRIVATE -UNDEBUG)
  target_include_directories(test-elementary-contract PRIVATE src/internal)
endif()

include(GNUInstallDirs)
install(TARGETS xcal EXPORT XcalTargets ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
install(FILES include/xc_acc.h include/xc_math.h include/xcalculus.h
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
