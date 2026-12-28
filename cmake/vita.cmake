# PS Vita target: links OGRE (port/build_ogre.sh). port/build_game.sh packs the VPK.
include("${VITASDK}/share/vita.cmake" REQUIRED)
set(TL_VITA_PORT "" CACHE PATH "TorchlightVita/port")
set(TL_VITA_PREFIX "$ENV{HOME}/torchlight-vita/prefix" CACHE PATH "private vitaGL and FreeType")
set(TL_OGRE_BUILD_DIR "$ENV{HOME}/torchlight-vita/build-ogre" CACHE PATH "OGRE for the Vita")
if(EXISTS "${TL_OGRE_BUILD_DIR}/lib")
    set(TL_HAVE_OGRE TRUE)
else()
    message(FATAL_ERROR "No OGRE at ${TL_OGRE_BUILD_DIR}: run port/build_ogre.sh")
endif()

function(tl_configure_platform target)
    # In the program itself: OGRE needs it, and tl_core comes before OGRE on the link line.
    target_sources(${target} PRIVATE src/platform/vita/platform_libc.cpp src/platform/vita/platform_alloc.cpp)
    target_compile_definitions(${target} PRIVATE TL_PLATFORM_VITA=1 _GNU_SOURCE TL_HAVE_OGRE=1
        OGRE_STATIC_LIB TL_OGRE_MEDIA_DIR="app0:/")
    target_include_directories(${target} SYSTEM PRIVATE
        "${TL_VITA_PORT}/include" "${TL_VITA_PREFIX}/include/freetype2"
        "${CMAKE_SOURCE_DIR}/external/ogre/Components/Overlay/include"
        "${CMAKE_SOURCE_DIR}/external/ogre/OgreMain/include"
        "${CMAKE_SOURCE_DIR}/external/ogre/RenderSystems/GLES2/include"
        "${CMAKE_SOURCE_DIR}/external/ogre/RenderSystems/GLSupport/include"
        "${CMAKE_SOURCE_DIR}/external/ogre/Components/RTShaderSystem/include"
        "${CMAKE_SOURCE_DIR}/external/ogre/PlugIns/STBICodec/include"
        "${TL_OGRE_BUILD_DIR}/include")
    target_link_directories(${target} PRIVATE "${TL_OGRE_BUILD_DIR}/lib" "${TL_VITA_PREFIX}/lib")
    # The stack size is read by vita-elf-create, which --gc-sections cannot see; the writable
    # segment starts well after the code, which leaves vita-elf-create room for its module data.
    target_link_options(${target} PRIVATE -Wl,--gc-sections -Wl,--wrap=stat -Wl,--undefined=sceUserMainThreadStackSize
        -Wl,--section-start=.init_array=0x82000000)
    # What runs every frame, side by side (tools/hot_order.py).
    if(EXISTS "${TL_VITA_PORT}/hot_functions.ld")
        target_link_options(${target} PRIVATE "-Wl,--section-ordering-file=${TL_VITA_PORT}/hot_functions.ld")
    endif()
    target_link_libraries(${target} PRIVATE
        -Wl,--start-group OgreMainStatic RenderSystem_GLES2Static OgreGLSupportStatic Codec_STBIStatic
        OgreRTShaderSystemStatic OgreOverlayStatic -Wl,--end-group
        freetype "${TL_VITA_PREFIX}/lib/libvitaGL.a" vitashark SceShaccCgExt SceShaccCg_stub mathneon taihen_stub
        SceGxm_stub SceDisplay_stub SceCtrl_stub SceTouch_stub SceAudio_stub SceCommonDialog_stub SceIme_stub
        SceAppMgr_stub SceSysmodule_stub SceKernelDmacMgr_stub SceRtc_stub ScePower_stub ScePgf_stub
        z m
        # Whole: libstdc++ refers to it only weakly, so the linker would leave parts out, and
        # std::thread then refuses to start and condition variables are null calls.
        -Wl,--whole-archive pthread -Wl,--no-whole-archive)
    vita_create_self(eboot.bin ${target} UNSAFE)
endfunction()
