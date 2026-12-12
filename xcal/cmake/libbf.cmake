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
