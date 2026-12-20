#version 430
uniform sampler2D first;
uniform sampler2D next;
uniform sampler2D subtitle;
uniform sampler2D lettering;
uniform float fade;
uniform float dissolve;
uniform bool colorReturn;
uniform float clockTime;
uniform float titleAlpha;
uniform float inkPos;
uniform float cAlpha;
uniform float subVeil;
uniform float grain;
uniform vec2 cPos;
out vec4 col;
float hash(vec2 p) {
    vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));
    p3+=dot(p3,p3.yzx+33.33);
    return fract((p3.x+p3.y)*p3.z);
}
float wash(vec2 p){
    vec2 cell=floor(p),f=fract(p);
    f=f*f*(3.-2.*f);
    return mix(mix(hash(cell),hash(cell+vec2(1,0)),f.x),
               mix(hash(cell+vec2(0,1)),hash(cell+vec2(1)),f.x),f.y);
}
float reveal(vec2 xy,float t){
    float n=(wash(xy*vec2(10.,13.))-.5)*.166+(wash(xy*vec2(39.,49.))-.5)*.084;
    n+=(wash(xy*vec2(104.,155.))-.5)*.052;
    // Reveal colour from a pair of overlapping radial masks.
    float d=length((xy-vec2(.693,.51))*vec2(1.03,.80));
    d=min(d,.287+length((xy-vec2(.204,.808))*vec2(.941,.775)));
    float f=1.-smoothstep(-.23,.23,d+n-mix(-.32,1.140,t));
    return mix(t,f,.71);
}
void main(){
    vec2 pos=gl_FragCoord.xy;
    vec2 xy=pos/vec2(1920.,1080.);
    vec3 rgb=texture(first,xy).rgb;
    if(dissolve>.0){
        float weight=colorReturn?reveal(xy,dissolve):dissolve;
        rgb=mix(rgb,texture(next,xy).rgb,weight);
    }
    float paper=hash(floor(pos*.7));
    if(titleAlpha>.0){
        vec2 a=texture(lettering,xy).rg;
        float dir=xy.x+.22*xy.y;
        float show=titleAlpha*(1.-smoothstep(inkPos-.20,inkPos+.20,dir+.023*paper));
        rgb=mix(rgb,vec3(.03,.15,.14),a.g*show*.64);
        rgb=mix(rgb,vec3(1.,.957,.829)*(.966+.046*paper),a.r*show);
    }
    float lum=dot(rgb,vec3(.21,.72,.07));
    float r=hash(pos+17.7*floor(clockTime*24.+.1))+hash(pos*1.616+361.*floor(clockTime*24.+.1))-1.;
    rgb+=grain*(.81*r+.20*(paper-.5))*(.76+.7*lum*(1.-lum));
    if(subVeil>.0){
        float b=smoothstep(.709,.966,xy.y);
        rgb*=1.-subVeil*b*(.26+.224*smoothstep(.28,.86,lum));
    }
    if(cAlpha>.0){
        vec2 q=(pos-cPos)/vec2(textureSize(subtitle,0));
        if(clamp(q,vec2(0),vec2(1))==q){
            vec3 a=texture(subtitle,q).rgb*cAlpha;
            rgb=mix(rgb,vec3(.009,.032,.035),.90*a.b);
            rgb=mix(rgb,vec3(.013,.038,.049),.80*a.g);
            rgb=mix(rgb,vec3(1.,.991,.951),a.r);
        }
    }
    col=vec4(mix(vec3(.017,.036,.042),rgb,fade),1.);
}
