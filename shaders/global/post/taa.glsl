

// https://discord.com/channels/237199950235041794/525510804494221312/955458285367066654
vec3 clipAABB(vec3 prevColor, vec3 minColor, vec3 maxColor) {
    vec3 pClip = 0.5 * (maxColor + minColor); // Center
    vec3 eClip = 0.5 * (maxColor - minColor); // Size

    // Flat channels have no valid history outside their single value.
    vec3 vClip = mix(prevColor - pClip, vec3(0), equal(eClip, vec3(0)));
    vec3 aUnit = abs(vClip / max(eClip, vec3(1e-6)));
    float denom = max(aUnit.x, max(aUnit.y, aUnit.z));

    return denom > 1.0 ? pClip + vClip / denom : pClip + vClip;
}

// From filmic SMAA presentation: https://research.activision.com/publications/archives/filmic-smaasharp-morphological-and-temporal-antialiasing
vec3 texture_catmullrom_fast(sampler2D colorTex, vec2 texcoord) {
    vec2 position = resolution * texcoord;
    vec2 centerPosition = floor(position - 0.5) + 0.5;
    vec2 f = position - centerPosition;
    vec2 f2 = f * f;
    vec2 f3 = f * f2;

    float c = 0.65;
    vec2 w0 = -c * f3 + 2.0 * c * f2 - c * f;
    vec2 w1 = (2.0 - c) * f3 - (3.0 - c) * f2 + 1.0;
    vec2 w2 = -(2.0 - c) * f3 + (3.0 - 2.0 * c) * f2 + c * f;
    vec2 w3 = c * f3 - c * f2;

    vec2 w12 = w1 + w2;
    vec2 tc12 = (centerPosition + w2 / w12) * resolutionInv;
    vec3 centerColor = texture(colorTex, vec2(tc12.x, tc12.y)).rgb;

    vec2 tc0 = (centerPosition - 1.0) * resolutionInv;
    vec2 tc3 = (centerPosition + 2.0) * resolutionInv;
    vec4 color = vec4(texture(colorTex, vec2(tc12.x, tc0.y)).rgb, 1.0) * (w12.x * w0.y) +
            vec4(texture(colorTex, vec2(tc0.x, tc12.y)).rgb, 1.0) * (w0.x * w12.y) +
            vec4(centerColor, 1.0) * (w12.x * w12.y) +
            vec4(texture(colorTex, vec2(tc3.x, tc12.y)).rgb, 1.0) * (w3.x * w12.y) +
            vec4(texture(colorTex, vec2(tc12.x, tc3.y)).rgb, 1.0) * (w12.x * w3.y);
    return color.rgb / color.a;
}

vec3 get_closest_depth(ivec2 FragCoord, float Depth) {
    vec3 MinDepth = vec3(FragCoord, Depth);
    for (int i = -2; i <= 2; i += 4) {
        for (int j = -2; j <= 2; j += 4) {
            ivec2 OffsetCoords = FragCoord + ivec2(i, j);
            float NewDepth = texelFetch(depthtex1, OffsetCoords, 0).x;
            #ifdef MC_GL_RENDERER_RADEON
                if (NewDepth <= 0.0) continue;
            #endif
            if (NewDepth < MinDepth.z) MinDepth = vec3(OffsetCoords, NewDepth);
        }
    }
    MinDepth.xy = (MinDepth.xy + 0.5) * resolutionInv;
    return vec3(MinDepth);
}

vec3 neighbourhoodClipping(sampler2D currTex, vec3 CurrentColor, vec3 prevColor, out vec3 maxColor) {
    vec3 minColor = CurrentColor;
    maxColor = CurrentColor;

    for (int x = -1; x <= 1; x++) {
        for (int y = -1; y <= 1; y++) {
            if (x == 0 && y == 0) continue;
            vec3 color = texelFetch(currTex, ivec2(gl_FragCoord.xy + vec2(x, y)), 0).rgb;
            minColor = min(minColor, color);
            maxColor = max(maxColor, color);
        }
    }
    return clipAABB(prevColor, minColor, maxColor);
}

// From "Filmic SMAA - Sharp Morphological and Temporal Antialiasing"
vec4 textureNicest(sampler2D sam, vec2 uv) {
    uv = uv * resolution + 0.5;
    vec2 iuv = floor(uv);
    vec2 fuv = fract(uv);
    fuv = max(min((fuv - 0.2) / (1 - 0.4), 1), 0);
    uv = iuv + fuv * fuv * (3.0 - 2.0 * fuv);
    uv = (uv - 0.5) / resolution;
    return texture(sam, uv);
}

vec3 TAA(inout vec3 Color, vec3 CurrentPos, vec2 PrevCoordCenter, bool IsDH) {
    // Current clipping needs a 1px ring. Mode 3 also searches 2px diagonals.
    vec2 PrevCoord = PrevCoordCenter;
    #if TAA_MODE == 3
        const float margin = 2.0;
    #else
        const float margin = 1.0;
    #endif
    if (any(lessThan(min(gl_FragCoord.xy, resolution - gl_FragCoord.xy), vec2(margin))))
        return Color;

    #if TAA_MODE == 3
        // depthtex1 contains only vanilla depths. Keep the LOD center and its own matrices.
        if (!IsDH) {
            vec3 ClosestSample = get_closest_depth(ivec2(gl_FragCoord.xy), CurrentPos.z);
            PrevCoord = CurrentPos.xy + toPrevScreenPos(ClosestSample.xy, ClosestSample.z, false).xy - ClosestSample.xy;
        }
    #endif
    if (any(lessThan(min(PrevCoord, 1.0 - PrevCoord), margin * resolutionInv)))
        return Color;

    #if TAA_MODE == 4
        vec3 PrevColor = textureNicest(gaux1, PrevCoord).rgb;
    #elif TAA_MODE == 3
        vec3 PrevColor = texture_catmullrom_fast(gaux1, PrevCoord).rgb;
    #else
        vec3 PrevColor = texture(gaux1, PrevCoord).rgb;
    #endif

    #ifndef DEBUG_DISABLE_NAN_PREVENTION
    if(any(isnan(PrevColor)) || any(isnan(Color))) {
        return vec3(0);
    }
    #endif

    if (PrevColor == vec3(0)) {
        return Color;
    }

    vec3 ClippingMaxColor;
    vec3 ClampedColor = neighbourhoodClipping(colortex0, Color, PrevColor, ClippingMaxColor);

    vec2 velocity = (texcoord - PrevCoord.xy) * resolution;
    #if TAA_MODE == 1
        float blendFactor = exp(-len2(velocity)) * 0.2 + 0.5;
    #elif TAA_MODE == 4
        float blendFactor = 0.5 * exp(-len2(velocity));
    #else
        float blendFactor = TAA_BLEND_FACTOR;
    #endif

    // Jessie's offcenter rejection (reduce ghosting)
    #if TAA_MODE != 4
        vec2 pixelOffset = 1.0 - abs(2.0 * fract(PrevCoord * resolution) - 1.0);
        float OffcenterRejection = sqrt(pixelOffset.x * pixelOffset.y) * TAA_OFFCENTER_REJECTION + (1 - TAA_OFFCENTER_REJECTION);
        blendFactor *= OffcenterRejection;
    #endif

    // Flicker reduction
    #if TAA_MODE == 2 || TAA_MODE == 3
        blendFactor = clamp(blendFactor + pow2(get_luminance((PrevColor - Color) / max(ClippingMaxColor, vec3(1e-6)))) * 0.15, 0, 1);
    #endif

    #if TAA_MODE == 4
        Color = mix(Color, PrevColor, blendFactor);
    #else
        Color = mix(Color, ClampedColor, blendFactor);
    #endif
    return Color;
}
