// Smooth squared-hinge energy for unit circles in a circular section.
// Variables: x0, y0, ..., xN-1, yN-1, container radius. Linear walls are
// enforced by the bound-constrained solver, not by this kernel.
#include <cmath>
#include <algorithm>
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif
extern "C" EXPORT double work(int n, double load, const double *p, double *g) {
    double r=p[2*n], e=load*r;
    std::fill(g,g+2*n,0.);
    g[2*n]=load;
    for(int i=0;i<2*n;i+=2){
        const double x=p[i],y=p[i+1],d2=x*x+y*y;
        if(d2>(r-1)*(r-1)){
            const double d=std::sqrt(d2), q=d+1-r, a=q/d;
            e+=.5*q*q;g[i]+=a*x;g[i+1]+=a*y;g[2*n]-=q;
        }
        for(int j=0;j<i;j+=2){
            const double u=x-p[j], v=y-p[j+1], s=u*u+v*v;
            if(s>=4.)continue;
            const double dist=std::sqrt(std::max(s,1.e-28)), h=dist-2., k=h/dist;
            e+=.5*h*h;
            g[i]+=k*u;g[i+1]+=k*v;g[j]-=k*u;g[j+1]-=k*v;
        }
    }
    return e;
}
