// n71m 自动旋转代理：读加速度计（IOHIDEventSystemClient），判定界面方向，用 SkyLight 转屏，
// 并把角度写进 Darwin 通知 com.refract.display-rotation，触摸插件（touch_plugin.c）据此换算触摸坐标。
// R = SkyLight 内部角度：0 竖屏 Home 在下，90 横屏 Home 在左（启动默认），180 竖屏倒置，270 横屏 Home 在右。
// n71m 未打 native_rotation 补丁，SLSSetDisplayRotation 直接传 R。
// 通知状态使用 DT /chosen display-rotation 约定 (1<<16) | ((360-R)%360)，touch_plugin.c 按 (360-val)%360 还原 R。
#include <CoreFoundation/CoreFoundation.h>
#include <CoreGraphics/CoreGraphics.h>
#include <dlfcn.h>
#include <math.h>
#include <notify.h>
#include <signal.h>
#include <stdio.h>
#include <unistd.h>

typedef struct __IOHIDEventSystemClient *ClientRef;
typedef struct __IOHIDServiceClient *ServiceRef;
typedef struct __IOHIDEvent *EventRef;
extern ClientRef IOHIDEventSystemClientCreateWithType(CFAllocatorRef, int, CFDictionaryRef);
extern void IOHIDEventSystemClientSetMatching(ClientRef, CFDictionaryRef);
extern CFArrayRef IOHIDEventSystemClientCopyServices(ClientRef);
extern int IOHIDServiceClientSetProperty(ServiceRef, CFStringRef, CFTypeRef);
extern void IOHIDEventSystemClientScheduleWithRunLoop(ClientRef, CFRunLoopRef, CFStringRef);
extern void IOHIDEventSystemClientRegisterEventCallback(ClientRef, void *, void *, void *);
extern int IOHIDEventGetType(EventRef);
extern double IOHIDEventGetFloatValue(EventRef, int);

#define NOTE "com.refract.display-rotation"
enum { BOOT_R = 90, ACCEL = 13, STABLE = 12 };          // 50 ms × 12 ≈ 0.6 s 稳定才转
static int (*set_rotation)(uint32_t display, int rotation);
static int current = -1, candidate = -1, stable, token;
static double fx, fy, fz;

static int classify(double x, double y, double z) {     // 平放或倾斜不够：-1（保持当前方向）
    if (fabs(z) > 0.85) return -1;
    if (fabs(x) > fabs(y)) return fabs(x) < 0.6 ? -1 : (x > 0 ? 90 : 270);
    return fabs(y) < 0.6 ? -1 : (y < 0 ? 0 : 180);
}
static void apply(int r) {
    int rc = set_rotation(CGMainDisplayID(), r);
    if (rc == 0) {
        notify_set_state(token, (1 << 16) | ((360 - r) % 360));
        notify_post(NOTE);
        current = r;
    }
    fprintf(stderr, "rotate R=%d rc=%d\n", r, rc);
    fflush(stderr);
}
static void on_event(void *t, void *r, void *s, EventRef e) {
    if (IOHIDEventGetType(e) != ACCEL) return;
    fx += (IOHIDEventGetFloatValue(e, ACCEL << 16) - fx) * 0.2;
    fy += (IOHIDEventGetFloatValue(e, (ACCEL << 16) | 1) - fy) * 0.2;
    fz += (IOHIDEventGetFloatValue(e, (ACCEL << 16) | 2) - fz) * 0.2;
    int c = classify(fx, fy, fz);
    if (c == candidate) stable++; else candidate = c, stable = 0;
    if (c >= 0 && c != current && stable >= STABLE) apply(c);
}
static void on_term(int sig) {
    (void)sig;
    _exit(0);
}
int main(void) {
    void *sky = dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight", RTLD_NOW);
    set_rotation = sky ? dlsym(sky, "SLSSetDisplayRotation") : NULL;
    if (!set_rotation) { fprintf(stderr, "no SLSSetDisplayRotation\n"); return 1; }
    notify_register_check(NOTE, &token);
    signal(SIGTERM, on_term);
    ClientRef c = IOHIDEventSystemClientCreateWithType(kCFAllocatorDefault, 1, NULL);
    int page = 0xff00, use = 3;
    CFNumberRef p = CFNumberCreate(0, kCFNumberIntType, &page), u = CFNumberCreate(0, kCFNumberIntType, &use);
    const void *k[2] = {CFSTR("PrimaryUsagePage"), CFSTR("PrimaryUsage")}, *v[2] = {p, u};
    IOHIDEventSystemClientSetMatching(c, CFDictionaryCreate(0, k, v, 2, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks));
    CFArrayRef a = IOHIDEventSystemClientCopyServices(c);
    long n = a ? CFArrayGetCount(a) : 0;
    fprintf(stderr, "accel services=%ld\n", n);
    fflush(stderr);
    int interval = 50000; CFNumberRef iv = CFNumberCreate(0, kCFNumberIntType, &interval);
    for (long i = 0; i < n; i++)
        IOHIDServiceClientSetProperty((ServiceRef)CFArrayGetValueAtIndex(a, i), CFSTR("ReportInterval"), iv);
    IOHIDEventSystemClientScheduleWithRunLoop(c, CFRunLoopGetCurrent(), kCFRunLoopDefaultMode);
    IOHIDEventSystemClientRegisterEventCallback(c, on_event, NULL, NULL);
    for (int tries = 0; tries < 240; tries++) {
        uint32_t d = CGMainDisplayID();
        if (d != 0) {
            apply(BOOT_R);
            if (current == BOOT_R) break;
        }
        usleep(250000);
    }
    CFRunLoopRun();
    return 0;
}
