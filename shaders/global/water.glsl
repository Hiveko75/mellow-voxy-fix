// Very simple and inaccurate, but it's better than nothing.
float water_fog(vec3 ScreenPos) {
    float TerrainDepth = texture(depthtex1, ScreenPos.xy).x;
    TerrainDepth = linearize_depth(TerrainDepth);
    float ScreenDepth = linearize_depth(ScreenPos.z);
    return smoothstep(0, 48, TerrainDepth - ScreenDepth) * WATER_FOG_STRENGTH;
}

vec3 get_water_normal(vec2 Coords, vec3 WorldNormal, float Dist) {
    if (abs(WorldNormal.y) < 0.99) {
        Coords -= frameTimeCounter * WATER_NORMAL_SPEED * normalize(WorldNormal.xz) * 3;
    }
    vec2 N = noise_water(Coords / WATER_NORMAL_SIZE, Dist) * WATER_NORMAL_STRENGTH;
    N *= inversesqrt(max(1.0, dot(N, N)));
    return vec3(N.x, N.y, sqrt(max(0.0, 1.0 - dot(N, N))));
}

vec3 sky_reflection(vec3 ReflectedVec, float WNy, float Fresnel, float Dither, float Dist, float Skylight, const bool ReflectSun) {
    if(Skylight < 0.0001) return vec3(0);
    #ifdef DIMENSION_OVERWORLD
        vec3 SunGlare = get_sun_glare(Dist);
        vec3 Reflection = get_sky(ReflectedVec, SunGlare);
        vec3 RefPlayerVec = view_player(ReflectedVec, false);
        #ifdef REFLECT_SUN
            if (WNy > 0.01 && ReflectSun) { // Prevent sun from being reflected on sides of blocks
                #ifdef ROUND_SUN
                    Reflection += round_sun(Dist, ReflectedVec) * isOutdoorsSmooth / Fresnel;
                #else
                    Reflection += square_sun(RefPlayerVec, ReflectedVec) * isOutdoorsSmooth / Fresnel;
                #endif
            }
        #endif
        #ifdef REFLECT_CLOUDS
            Reflection = get_clouds(ReflectedVec, RefPlayerVec * furthest, RefPlayerVec, SunGlare, Reflection, Dither);
        #endif
        return Reflection * Skylight;
    #else
        return to_linear(fogColor.rgb) * Skylight;
    #endif
}

float flipped_image_ref(vec3 RVec, vec3 ViewPos, bool IsDH, out vec3 SamplePos, out bool IsDHReal) {
    #ifdef DISTANT_HORIZONS
    float Offset = min(1000, 50 + dhRenderDistance / 4);
    #else
    float Offset = 50 + far / 4;
    #endif

    SamplePos = view_screen(ViewPos + RVec * Offset, IsDH);
    #ifdef DISTANT_HORIZONS
        if (!IsDH && SamplePos.z >= 1.0)
            SamplePos = view_screen(ViewPos + RVec * Offset, true);
    #endif
    if(SamplePos.xy == vec2(clamp(SamplePos.x, -0.2, 1.2), clamp(SamplePos.y, 0, 1))) {
        float RealDepth = get_depth_solid_lq(SamplePos.xy, IsDHReal);
        if(SamplePos.z < 1 && SamplePos.z > 0.56 && RealDepth < 1) {
            SamplePos.z = RealDepth;
            vec3 ViewPosReal = screen_view(SamplePos, IsDHReal);
            if(len2(ViewPosReal) + 25 > len2(ViewPos)) {
                return 1 - linstep(0.5, 0.7, abs(SamplePos.x - 0.5));
            }
        }
    }
    return 0.0;
}

float ssr(vec3 RVec, vec3 ScreenPos, vec3 ViewPos, float Fresnel, float Dither, bool IsDH, out vec3 ExpectedPos) {
    // Convert RVec to screenspace
    vec3 Offset = normalize(view_screen(ViewPos + RVec, IsDH) - ScreenPos);
    vec3 Len = (step(0, Offset) - ScreenPos) / Offset;
    float MinLen = min(Len.y, Len.z) / SSR_STEPS;
    Offset *= MinLen;

    ExpectedPos = ScreenPos + Offset * Dither;
    for (int i = 1; i <= SSR_STEPS; i++) {
        // The ray stays in its original projection. Fall back on a layer crossing.
        bool sampleIsDH;
        float RealDepth = get_depth_solid_lq(ExpectedPos.xy, sampleIsDH);
        if (sampleIsDH != IsDH) return 0.0;
        if (RealDepth < 0.56) {
            break;
        }

        if (ExpectedPos.z > RealDepth) {
            // Depth based rejection
            if (ExpectedPos.z - RealDepth > abs(Offset.z * (0.5 * SSR_STEPS))) {
                break;
            }

            // Binary refinement
            for (int j = 1; j <= int(round(Fresnel * 3)); j++) {
                Offset /= 2;
                vec3 EPos1 = ExpectedPos - Offset;
                float RDepth1 = get_depth_solid_lq(EPos1.xy, sampleIsDH);
                if (sampleIsDH != IsDH) return 0.0;
                if (EPos1.z > RDepth1) {
                    ExpectedPos = EPos1;
                }
            }
            return 1.0 - linstep(0.5, 0.7, abs(0.5 - ExpectedPos.x));
        }
        ExpectedPos += Offset;
    }
    return 0.0;
}

vec3 get_reflection(vec3 ScreenPos, vec3 ViewPos, vec3 ViewPosN, vec3 WaterNormal, float Dither, float Fresnel, float Smoothness, float WNy, float Skylight, const bool ReflectSun, bool IsDH) {
    vec3 ReflectedVec = reflect(ViewPosN, WaterNormal);
    float Hit = 0;
    vec3 RayPos; bool _IsDHReal = false;
    #if REFLECTIONS == 2
        Hit = ssr(ReflectedVec, ScreenPos, ViewPos, Fresnel, Dither, IsDH, RayPos);
        #ifdef DISTANT_HORIZONS
            if(Hit < 0.01) {
                Hit = flipped_image_ref(ReflectedVec, ViewPos, IsDH, RayPos, _IsDHReal);
            } else {
                _IsDHReal = IsDH;
            }
        #endif
    #elif REFLECTIONS == 3
        Hit = flipped_image_ref(ReflectedVec, ViewPos, IsDH, RayPos, _IsDHReal);
    #endif

    vec3 FinalColor = vec3(0);
    if(Hit > 0) {
        vec2 PrevPos = toPrevScreenPos(RayPos.xy, RayPos.z, _IsDHReal);
        #ifdef ROUGH_REFLECTIONS
            if(Smoothness < 1) {
                float BlurSize = 500 * distance(ViewPos, screen_view(RayPos, _IsDHReal)) * smoothness_to_roughness(Smoothness);
                FinalColor = blur_variable(PrevPos.xy, BlurSize, gaux1) * Hit;
            } else 
        #endif
            FinalColor = texture(gaux1, PrevPos).rgb * Hit;  
    } 
    if(Hit < 1) {
        float Dist = dot(ReflectedVec, sunPosN);
        FinalColor += (1 - Hit) * sky_reflection(ReflectedVec, WNy, Fresnel, Dither, Dist, Skylight, ReflectSun);
    }
    return FinalColor;
}

vec4 get_fancy_water(vec3 ScreenPos, vec3 ViewPos, vec3 ViewPosN, vec3 PlayerPos, vec4 BaseColor, float SkyBrightness, mat3 TBN, float Dither, bool IsDH) {
    #ifndef DISTANT_HORIZONS
        if (isEyeInWater == 0) {
            BaseColor.a = min(BaseColor.a + water_fog(ScreenPos), 1);
        }
    #endif

    #if REFLECTIONS != 0
        vec3 WorldNormal = view_player(TBN[2], IsDH);
        #ifdef WATER_NORMALS
            vec3 NormalMap = get_water_normal(PlayerPos.xz + cameraPosition.xz, WorldNormal, -ViewPos.z);
            vec3 WaterNormal = TBN * NormalMap;
        #else
            vec3 WaterNormal = TBN[2];
        #endif

        #if (defined PBR_NORMAL) && (WATER_TEXTURE_MODE != 2)
            vec3 PackNormal; float PackAo;
            decode_normal(texcoord, PackNormal, PackAo);
            WaterNormal = mat3(TBN[0], TBN[1], WaterNormal) * PackNormal;
        #endif

        float Fresnel = schlick(-ViewPosN, WaterNormal, 0.02);

        if (WorldNormal.y > -0.01) { // Prevent reflections underwater and other weird scenarios
            vec3 Reflection = get_reflection(ScreenPos, ViewPos, ViewPosN, WaterNormal, Dither, Fresnel, 1, WorldNormal.y, SkyBrightness, true, IsDH);
            BaseColor.rgb += Reflection * Fresnel;
        }
    #endif

    return BaseColor;
}

vec4 get_puddles(vec3 ScreenPos, vec3 ViewPos, vec3 ViewPosN, vec3 PlayerPos, float SkyBrightness, mat3 TBN, float Dither, bool IsDH) {
    vec4 Color = vec4(0, 0, 0, f_WATER_ALPHA);
    #if REFLECTIONS != 0
        #ifdef WATER_NORMALS
            vec3 NormalMap = get_water_normal((PlayerPos.xz + cameraPosition.xz) * 6, vec3(0, 1, 0), -ViewPos.z);
            vec3 WaterNormal = player_view(NormalMap.xzy, IsDH); // We can do water puddles without TBN for better performance
        #else
            vec3 WaterNormal = TBN[2];
        #endif

        float Fresnel = schlick(-ViewPosN, WaterNormal, 0.02);

        vec3 Reflection = get_reflection(ScreenPos, ViewPos, ViewPosN, WaterNormal, Dither, Fresnel, 1, 1, SkyBrightness, true, IsDH);
        Color.rgb += Reflection * Fresnel;
    #endif

    return Color;
}