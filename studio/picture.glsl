#version 430
uniform sampler2D rawA;
uniform sampler2D rawB;
uniform sampler2D vectors;
uniform bool advect;
uniform float frac;
uniform float focus;
uniform float time;
uniform float panZ;
uniform vec2 center;
uniform float detail;
uniform float ev;
uniform float warmth;
uniform float gold;
uniform float motes;
uniform float grain;
uniform float chroma;
uniform float win;
uniform vec2 adjust;
uniform vec3 whitegain;
uniform float saturation;
out vec4 col;
float max3(vec3 c){return max(c.r,max(c.g,c.b));}
float luma(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
float hash(vec2 p){
   vec3 a=fract(vec3(p.xyx)*vec3(.1093,.1269,.1033));
   a+=dot(a,a.yzx+31.71);
   return fract((a.x+a.y)*a.z);
}
float noise(vec2 p){
    vec2 u=floor(p),f=fract(p);f=f*f*(3.-2.*f);
    return mix(mix(hash(u),hash(u+vec2(1,0)),f.x),mix(hash(u+vec2(0,1)),hash(u+1.),f.x),f.y);
}
vec3 cr9(sampler2D tex,vec2 uv){
    vec2 s=vec2(textureSize(tex,0));
    vec2 q=uv*s;
    vec2 cell=floor(q-.5)+.5;
    vec2 f=q-cell;
    vec2 w0=f*(-.5+f*(1.-.5*f));
    vec2 w1=1.+f*f*(-2.5+1.5*f);
    vec2 w2=f*(.5+f*(2.-1.5*f));
    vec2 w3=f*f*(-.5+.5*f);
    vec2 w12=w1+w2;
    vec2 m=(cell+w2/w12)/s;
    vec2 a=(cell-1.)/s;
    vec2 b=(cell+2.)/s;
    return texture(tex,m).rgb*(w12.x*w12.y)
      +texture(tex,a).rgb*(w0.x*w0.y)+texture(tex,b).rgb*(w3.x*w3.y)
      +texture(tex,vec2(a.x,m.y)).rgb*(w0.x*w12.y)+texture(tex,vec2(b.x,m.y)).rgb*(w3.x*w12.y)
      +texture(tex,vec2(m.x,a.y)).rgb*(w12.x*w0.y)+texture(tex,vec2(m.x,b.y)).rgb*(w12.x*w3.y)
      +texture(tex,vec2(a.x,b.y)).rgb*(w0.x*w3.y)+texture(tex,vec2(b.x,a.y)).rgb*(w3.x*w0.y);
}
float dust(vec2 xy,float t,float index) {
    vec2 v=(xy-.5)*vec2(1.778,1.)*index;
    v.y+=t*.047*index/10.;v.x+=.18*sin(v.y*.5+t*.37+index);
    vec2 i=floor(v);
    float key=hash(i*1.47+index);
    vec2 c=.15+.7*vec2(hash(i),hash(i.yx+2.45))+vec2(.085*sin(t*.72+key*46.),.072*cos(t*.35+key*4.));
    vec2 d=fract(v)-c;
    float k=length(d)/(.005+key*key*.013);
    return (1.-smoothstep(.15,1.28,k))*step(.64,key)*(.53+.47*sin(key*102.+t*1.63))*(.95-.75*xy.y);
}
vec3 boxblur(sampler2D src, vec2 p, vec2 dx){
    return .25*(texture(src,p+dx).rgb+texture(src,p+vec2(-dx.x,dx.y)).rgb+
                texture(src,p+vec2(dx.x,-dx.y)).rgb+texture(src,p-dx).rgb);
}
void main(){
    vec2 xy=gl_FragCoord.xy/vec2(1920.,1080.);
    vec2 p=(xy-.5)*adjust/panZ+center;
    vec2 a=p,b=p;
    float weight=frac;
    if(advect){
        // Reproject time between neighbouring rendered animation frames. Revert to
        // a short cross-fade around occlusions and at the edges of fine spray.
        vec2 k=1./vec2(textureSize(vectors,0));
        vec4 uv=texture(vectors,p);
        vec2 f0=uv.rg;vec2 f1=uv.ba;
        for(int j=0;j<2;j++){
            f0=mix(f0,texture(vectors,p-frac*f0*k).rg,.73);
            f1=mix(f1,texture(vectors,p-(1.-frac)*f1*k).ba,.73);
        }
        float err=length(f0+f1);
        float quality=1.-smoothstep(.53,2.8+.1*(length(f0)+length(f1)),err);
        vec2 linear=(f0-f1)*.5;
        a=clamp(p-k*frac*linear*quality,k*.25,1.-k*.25);
        b=clamp(p+k*(1.-frac)*linear*quality,k*.25,1.-k*.25);
        weight=mix(smoothstep(.16,.84,frac),frac,.23+.77*quality);
    }
    vec3 c=cr9(rawA,a);
    if(weight>.004)c=mix(c,cr9(rawB,b),weight);
    vec2 dx=1./vec2(textureSize(rawA,0));
    vec3 blur=boxblur(rawA,a,dx);
    if(weight>.004)blur=mix(blur,boxblur(rawB,b,dx),weight);
    float hi=luma(c-blur);
    c+=clamp(hi,-.085,.085)*detail;
    c=max(c,vec3(0.));
    c*=whitegain;
    float y=luma(c);
    c=mix(vec3(y),c,saturation);
    if(gold>0.){
        float hl=smoothstep(.58,.98,max3(c))*smoothstep(.48,.86,y);
        float ripple=0.4*noise(42.*p+vec2(time*.6,time*1.5))+.6*noise(p*vec2(92.,290.)+vec2(-time*2.2,time*3.9));
        c+=vec3(1.,.91,.67)*gold*hl*(ripple-.43)*.36;
    }
    if(win>0.){
        float sun=noise(xy*vec2(6.,3.5)+vec2(.19*sin(time*.82),.16*cos(time*.6)));
        c*=1.+win*.084*(sun-.5);
    }
    if(motes>0.){
        float fleck=dust(xy,time,9.1)+.5*dust(xy,time+9.,14.05);
        c+=vec3(1.,.89,.59)*motes*fleck*(.18+.32*smoothstep(.10,.68,y));
    }
    c*=vec3(1.0+.047*warmth,1.0+.011*warmth,1.0-.033*warmth);
    c*=exp2(ev);
    // Subtle optical falloff, gentle toe and a hint of cool in the low values.
    vec2 delta=xy-.5;
    c*=1.-.36*pow(dot(delta,delta),1.37);
    c+=vec3(.006,.008,.012)*(1.-smoothstep(.03,.28,luma(c)));
    col=vec4(c,1.);
}
