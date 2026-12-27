# Compiles the engine's non-rendering half (formats, game logic, Vita platform layer) for the Vita,
# from an unmodified Torchlight Rekindled checkout. No OGRE, no third-party scripts.
cmake_minimum_required(VERSION 3.16)
project(torchlight-vita-core C CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(TL_SRC "$ENV{HOME}/torchlight-vita/src/src" CACHE PATH "Rekindled's src/")
file(GLOB_RECURSE FORMATS ${TL_SRC}/formats/*.cpp)
file(GLOB_RECURSE CORE ${TL_SRC}/core/*.cpp)
file(GLOB PLATFORM ${CMAKE_CURRENT_SOURCE_DIR}/../platform/vita/*.cpp)
add_library(tl_formats STATIC ${FORMATS})
add_library(tl_core STATIC ${CORE} ${PLATFORM})
foreach(t tl_formats tl_core)
    target_include_directories(${t} PUBLIC ${TL_SRC})
    target_compile_definitions(${t} PUBLIC TL_PLATFORM_VITA=1 _GNU_SOURCE)
    target_compile_options(${t} PRIVATE -Wall -Wextra -Wno-unused-parameter -Wno-psabi
        -ffp-contract=off -ffunction-sections -fdata-sections)
endforeach()
target_link_libraries(tl_core PUBLIC tl_formats)
