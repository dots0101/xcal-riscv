/* SPDX-License-Identifier: MIT
 * Generated and certified with exact integers by tools/gauss_tables.py. */
#ifndef XC_GAUSS_GEOMETRY_H
#define XC_GAUSS_GEOMETRY_H
#include <stdint.h>
typedef struct { int32_t exponent; uint32_t limbs[2]; } xc_gauss_factor;
typedef struct { unsigned radius_eighths; xc_gauss_factor factors[7]; } xc_gauss_geometry;
static const unsigned xc_gauss_node_counts[] = {16, 24, 32, 48, 64, 96, 128};
static const xc_gauss_geometry xc_gauss_geometries[] = {
    {9, {
        {-20, {0x37b888c3u, 0xf13909cau}},
        {-31, {0x34bcbf53u, 0xb3b8ecbau}},
        {-42, {0xd52cf93fu, 0x85e6d162u}},
        {-65, {0xc3092804u, 0x94a80486u}},
        {-88, {0x4845588au, 0xa5096dcfu}},
        {-134, {0xf65d3762u, 0xcb6963c7u}},
        {-180, {0xb19d36bbu, 0xfab5a58eu}},
    }},
    {10, {
        {-29, {0x0b60b60cu, 0xb60b60b6u}},
        {-45, {0x0b60b60cu, 0xb60b60b6u}},
        {-61, {0x0b60b60cu, 0xb60b60b6u}},
        {-93, {0x0b60b60cu, 0xb60b60b6u}},
        {-125, {0x0b60b60cu, 0xb60b60b6u}},
        {-189, {0x0b60b60cu, 0xb60b60b6u}},
        {-253, {0x0b60b60cu, 0xb60b60b6u}},
    }},
    {12, {
        {-42, {0x7ed5d622u, 0xed10f848u}},
        {-64, {0xde0f00a8u, 0xcc237de8u}},
        {-86, {0xf5eab3d6u, 0xafc8d677u}},
        {-130, {0x2b2edf76u, 0x825818b1u}},
        {-175, {0x7a502314u, 0xc14cd9afu}},
        {-264, {0x9ad8249du, 0xd48fa9abu}},
        {-353, {0xab3e683au, 0xe9bdcba6u}},
    }},
    {13, {
        {-46, {0x3139dadbu, 0x82808a93u}},
        {-71, {0xaf1864f5u, 0xa96a2f15u}},
        {-96, {0xe950f119u, 0xdbee278bu}},
        {-145, {0x45e2b230u, 0xb951f2d7u}},
        {-194, {0x02bed1d0u, 0x9c28102fu}},
        {-293, {0x63309fb0u, 0xddc02ffeu}},
        {-391, {0x38090b6fu, 0x9d72f597u}},
    }},
    {15, {
        {-55, {0xe48dc55au, 0xeed55ae3u}},
        {-83, {0x765aa501u, 0x973453e1u}},
        {-112, {0x018c9c63u, 0xbf742662u}},
        {-169, {0x2c7b8815u, 0x99792218u}},
        {-227, {0xed064701u, 0xf60dee7du}},
        {-341, {0x3b69fe3au, 0x9e1d04f5u}},
        {-456, {0x0caaabffu, 0xcb34aa7fu}},
    }},
    {16, {
        {-58, {0xcd564edau, 0xa915a2acu}},
        {-88, {0xb057942au, 0x802fcb12u}},
        {-119, {0xa4bff58au, 0xc25cc030u}},
        {-180, {0x5912af9eu, 0xdf6b48e4u}},
        {-240, {0x4b155505u, 0x8068eeaau}},
        {-362, {0xfe6c1c96u, 0xa9ac8149u}},
        {-484, {0xbb814caeu, 0xe032a2b6u}},
    }},
    {32, {
        {-93, {0xd6729507u, 0xe79785b5u}},
        {-140, {0x20b0ae47u, 0x9597265au}},
        {-188, {0xef645e77u, 0xc13f678du}},
        {-283, {0x9057233bu, 0xa140859cu}},
        {-378, {0x805c7258u, 0x868dc99du}},
        {-569, {0xc420a4b8u, 0xbb5f99b1u}},
        {-759, {0xc24a6505u, 0x8276b946u}},
    }},
    {64, {
        {-125, {0x021a9a98u, 0x9b70591fu}},
        {-189, {0xb70f96f4u, 0xa58662a0u}},
        {-253, {0x0c6692a9u, 0xb043f70eu}},
        {-381, {0x4ccac7f8u, 0xc7e1f1a5u}},
        {-509, {0x70497921u, 0xe2a9ffcdu}},
        {-764, {0x227595b6u, 0x91bc84c8u}},
        {-1020, {0x8abca720u, 0xbb67ed70u}},
    }},
    {128, {
        {-157, {0x28e6d199u, 0x8d0305b1u}},
        {-237, {0xac7426c6u, 0x8f3c5717u}},
        {-317, {0x78508cd6u, 0x917ea30bu}},
        {-477, {0xc23ba7f4u, 0x961ebc2du}},
        {-637, {0x2d8d820eu, 0x9ae47a03u}},
        {-957, {0x172849a4u, 0xa4e5b6f3u}},
        {-1277, {0x62e4e520u, 0xaf8c6375u}},
    }},
    {256, {
        {-189, {0x2334704eu, 0x89a3607bu}},
        {-285, {0x51332a48u, 0x8a2d55bau}},
        {-381, {0xcdc56476u, 0x8ab7d540u}},
        {-573, {0xa3cb7bd2u, 0x8bce754eu}},
        {-765, {0xf810fdb5u, 0x8ce744ffu}},
        {-1149, {0x391f9c7cu, 0x8f1f84e6u}},
        {-1533, {0x68be78a2u, 0x9160b87eu}},
    }},
    {512, {
        {-221, {0x50efb7e0u, 0x88cf02c8u}},
        {-333, {0x474f98edu, 0x88f13b9du}},
        {-445, {0xb82e6af2u, 0x89137d01u}},
        {-669, {0x9ab1f2d9u, 0x89581981u}},
        {-893, {0x206882c8u, 0x899cd859u}},
        {-1341, {0xe01b6405u, 0x8a26bd53u}},
        {-1789, {0xe2c455ceu, 0x8ab12c7bu}},
    }},
};
#endif
