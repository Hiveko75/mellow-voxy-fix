float noise(vec2 Coords) {
    float color = texture(noisetex, (Coords)/noiseTextureResolution*0.75).x;
	float Detail = texture(noisetex, (Coords)/noiseTextureResolution*5).x * 0.1;
    return max(color - Detail,0);
}

vec2 noise_water(vec2 Coords, float Dist) {
    float Attenuation = 1 - linstep(24, 96, Dist) * 0.75;
    vec2 color = (texture(noisetex, (Coords - frameTimeCounter * WATER_NORMAL_SPEED * 0.4) / vec2(12, 12)).yz * 2 - 1) * 0.05;
    color += (texture(gaux4, (Coords + frameTimeCounter * WATER_NORMAL_SPEED) / vec2(96, 48)).yz * 2 - 1) * 0.8;
    return color * Attenuation;

}


float fbm_fast(vec2 x, int detail) {
    float v = 0.0;
    float a = 0.5;
    vec2 shift = vec2(100);
    // Rotate to reduce axial bias
    mat2 rot = mat2(cos(0.5), sin(0.5), -sin(0.5), cos(0.50));
    for (int i = 0; i < detail; ++i) {
    	v += a * texture(noisetex, x/noiseTextureResolution).x;
    	x = rot * x * 2.0 + shift;
    	a *= 0.5;
    }
    return v;
}

vec2 hash2(vec2 p) {
    p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
    return fract(sin(p) * 43758.5453);
}

float ign(vec2 Pos, const bool Animate) {
    if(Animate) {
    	float FrameMod = frameCounter % 64;
    	Pos += 5.588238f * FrameMod;
    }

    return fract(52.9829189 * fract(0.06711056 * Pos.x + 0.00583715 * Pos.y));
}

float dither(vec2 Pos) {
    // Interleaved gradient noise
    #if TAA_MODE != 0

    return ign(Pos, true);
	#endif
    // Use bayer dither when TAA is disabled because it's more visually pleasing
    return ign(Pos, false);
}
