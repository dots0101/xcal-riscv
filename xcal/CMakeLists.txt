cmake_minimum_required(VERSION 3.20)
project(Xcal VERSION 0.2.0 LANGUAGES C)

set(XCAL_BACKEND "software" CACHE STRING "Reduction backend: software, custom1 or mmio")
set_property(CACHE XCAL_BACKEND PROPERTY STRINGS software custom1 mmio)
option(XCAL_BUILD_TOOLS "Build the file-based solve/verify command" ON)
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

add_library(xcal STATIC src/xc_acc.c src/xc_sparse.c src/xc_verify.c src/xc_verify_adaptive.c src/xc_certified.c src/xc_vector.c
                       src/xcalculus.c src/xcal_ref.c $<TARGET_OBJECTS:xcal_math>)
add_library(Xcal::xcal ALIAS xcal)
# The adaptive verifier uses FMA. RV32IMFD emits fmadd.d; RV32IM links the
# target's software libm. Both execute on RISC-V, with no host arithmetic call.
target_link_libraries(xcal PUBLIC m)
target_include_directories(xcal PUBLIC $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
                                      $<INSTALL_INTERFACE:include/xcal>)
if(XCAL_BACKEND STREQUAL "custom1")
  target_compile_definitions(xcal PUBLIC XCAL_DOT_NATIVE=1)
elseif(XCAL_BACKEND STREQUAL "mmio")
  target_sources(xcal PRIVATE src/xc_acc_mmio.c src/xc_mmio_backend.c)
  target_compile_definitions(xcal PRIVATE XCAL_DOT_MMIO=1)
  set_source_files_properties(src/xc_acc.c PROPERTIES COMPILE_DEFINITIONS
     "xc_dot64=xc_dot64_software_backend;xc_sum64=xc_sum64_software_backend")
  set_source_files_properties(src/xc_sparse.c PROPERTIES COMPILE_OPTIONS
     "-include;${CMAKE_CURRENT_SOURCE_DIR}/include/xc_mmio_backend.h")
endif()
foreach(target xcal xcal_math)
  set_target_properties(${target} PROPERTIES C_STANDARD 11 C_STANDARD_REQUIRED YES POSITION_INDEPENDENT_CODE YES)
  target_compile_options(${target} PRIVATE -ffreestanding -fno-builtin -fno-fast-math
                         -ffp-contract=off -fexcess-precision=standard -ffunction-sections -fdata-sections)
endforeach()
target_compile_options(xcal PRIVATE -Wall -Wextra -Werror)

if(XCAL_BUILD_TOOLS)
  add_executable(xcal-tool examples/xcal_tool.c)
  set_target_properties(xcal-tool PROPERTIES OUTPUT_NAME xcal)
  target_link_libraries(xcal-tool PRIVATE Xcal::xcal)
  target_compile_options(xcal-tool PRIVATE -Wall -Wextra -Werror -ffp-contract=off -fno-fast-math)
  if(CMAKE_SYSTEM_NAME STREQUAL "Generic")
    enable_language(ASM)
    target_sources(xcal-tool PRIVATE integrations/rv32emu/start.S integrations/rv32emu/syscalls.c)
    target_link_options(xcal-tool PRIVATE -nostartfiles -Wl,--gc-sections
      -T${CMAKE_CURRENT_SOURCE_DIR}/integrations/rv32emu/linker.ld)
    set_property(TARGET xcal-tool APPEND PROPERTY LINK_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/integrations/rv32emu/linker.ld)
    set_target_properties(xcal-tool PROPERTIES SUFFIX ".elf")
  endif()
endif()

include(GNUInstallDirs)
install(TARGETS xcal EXPORT XcalTargets ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
install(FILES include/xcal.h include/xc_acc.h include/xc_math.h include/xcalculus.h
              include/xc_vector.h include/xc_sparse.h include/xc_verify.h include/xc_verify_adaptive.h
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
