/* A9 (AGXMetalA9 / AGXA9Family*) OpenGL-on-Metal 驱动垫片。
 *
 * 作为 AppleMetalOpenGLRenderer 的附加依赖加载（与 refract-gl-window.dylib 并列，排在它前面），
 * 只影响实际加载 OpenGL GPU 渲染器的进程，不干扰 WindowServer 等普通 Metal 进程。
 *
 * 复用 t7001 的 agx_base_draw.c（baseVertex/baseInstance 顶点缓冲平移）与 agx_bc.c（BC/S3TC/RGTC 软解），
 * 补齐 A9 上 OpenGL-on-Metal 所需的 5 处修复：
 *  1. newRenderPipelineStateWithDescriptor:options:reflection:error: 补齐反射中缺失的 UBO/固定管线 uniform 缓冲名；
 *  2. AGXA9FamilyTexture canGenerateMipmapLevels 改 NO（避免 21G115 CPU mipmap 路径 abort）；
 *  3. drawPrimitives/drawIndexedPrimitives baseVertex/baseInstance 回退 + dispatchThreads 非均匀线程组回退；
 *  4. 多重采样附件 MTLStoreActionUnknown 提前改成 MTLStoreActionStore（防 3D 固件 lockup）；
 *  5. BC 压缩纹理软件解码并注册 refractDecodesBC（供 gl_window_shim.m 开启块大小修复与无缝立方体贴图）。
 */
#include <objc/message.h>
#include <objc/runtime.h>
#include <os/lock.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern id MTLCreateSystemDefaultDevice(void);

typedef struct { uint64_t width, height, depth; } mtl_size;

static IMP new_texture_orig;

static const struct bc_format_s *bc_format_of(id desc);
static id new_texture_bc(id self, SEL cmd, id desc);

static id new_texture(id self, SEL cmd, id desc)
{
    if (bc_format_of(desc))
        return new_texture_bc(self, cmd, desc);
    return ((id (*)(id, SEL, id))new_texture_orig)(self, cmd, desc);
}

#define MAX_DRAW_CLASSES 4
static struct { Class cls; IMP draw, indexed; } draw_orig[MAX_DRAW_CLASSES];

typedef struct { id self; Class cls; } draw_frame;
static __thread draw_frame draw_running[2];

typedef struct { int indexed; draw_frame saved; } draw_scope;
static void draw_leave(draw_scope *scope) { draw_running[scope->indexed] = scope->saved; }

static IMP orig_after(id self, int indexed, Class *found)
{
    Class start = draw_running[indexed].self == self && draw_running[indexed].cls
        ? class_getSuperclass(draw_running[indexed].cls) : object_getClass(self);
    for (Class k = start; k; k = class_getSuperclass(k))
        for (unsigned i = 0; i < MAX_DRAW_CLASSES; i++)
            if (draw_orig[i].cls == k && (indexed ? draw_orig[i].indexed : draw_orig[i].draw)) {
                *found = k;
                return indexed ? draw_orig[i].indexed : draw_orig[i].draw;
            }
    *found = 0;
    return 0;
}

#define CALL_ORIG(indexed, type, ...) do { \
        Class k_; IMP f_ = orig_after(self, indexed, &k_); \
        if (!f_) break; \
        __attribute__((cleanup(draw_leave))) draw_scope scope_ = {indexed, draw_running[indexed]}; \
        draw_running[indexed].self = self; draw_running[indexed].cls = k_; \
        ((type)f_)(__VA_ARGS__); \
    } while (0)

static int defines(Class cls, SEL sel)
{
    unsigned n = 0, found = 0;
    Method *list = class_copyMethodList(cls, &n);
    for (unsigned i = 0; i < n && !found; i++)
        found = method_getName(list[i]) == sel;
    free(list);
    return found;
}

#include "../../../../t7001/macos12/rootfs/agx_base_draw.c"
#include "../../../../t7001/macos12/rootfs/agx_bc.c"

static void draw_base(id self, SEL cmd, uint64_t type, uint64_t start, uint64_t count, uint64_t instances, uint64_t base)
{
    vb_state *shifted;
    uint32_t moved;
    if (base == 0)
        ((void (*)(id, SEL, uint64_t, uint64_t, uint64_t, uint64_t))objc_msgSend)
            (self, sel_registerName("drawPrimitives:vertexStart:vertexCount:instanceCount:"), type, start, count, instances);
    else if (vb_shift(self, 0, base, &shifted, &moved)) {
        ((void (*)(id, SEL, uint64_t, uint64_t, uint64_t, uint64_t))objc_msgSend)
            (self, sel_registerName("drawPrimitives:vertexStart:vertexCount:instanceCount:"), type, start, count, instances);
        vb_restore(self, shifted, moved);
    } else
        CALL_ORIG(0, void (*)(id, SEL, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t), self, cmd, type, start, count, instances, base);
}

static void draw_indexed_base(id self, SEL cmd, uint64_t type, uint64_t count, uint64_t index_type, id buffer, uint64_t offset,
                              uint64_t instances, int64_t base_vertex, uint64_t base_instance)
{
    vb_state *shifted;
    uint32_t moved;
    if (base_vertex == 0 && base_instance == 0)
        ((void (*)(id, SEL, uint64_t, uint64_t, uint64_t, id, uint64_t, uint64_t))objc_msgSend)
            (self, sel_registerName("drawIndexedPrimitives:indexCount:indexType:indexBuffer:indexBufferOffset:instanceCount:"),
             type, count, index_type, buffer, offset, instances);
    else if (vb_shift(self, base_vertex, base_instance, &shifted, &moved)) {
        ((void (*)(id, SEL, uint64_t, uint64_t, uint64_t, id, uint64_t, uint64_t))objc_msgSend)
            (self, sel_registerName("drawIndexedPrimitives:indexCount:indexType:indexBuffer:indexBufferOffset:instanceCount:"),
             type, count, index_type, buffer, offset, instances);
        vb_restore(self, shifted, moved);
    } else
        CALL_ORIG(1, void (*)(id, SEL, uint64_t, uint64_t, uint64_t, id, uint64_t, uint64_t, int64_t, uint64_t),
                  self, cmd, type, count, index_type, buffer, offset, instances, base_vertex, base_instance);
}

static uint64_t divisor_at_most(uint64_t n, uint64_t limit)
{
    if (n == 0 || limit == 0)
        return 1;
    for (uint64_t d = limit < n ? limit : n; d > 1; d--)
        if (n % d == 0)
            return d;
    return 1;
}

static void dispatch_threads(id self, SEL cmd, mtl_size threads, mtl_size group)
{
    mtl_size g = {divisor_at_most(threads.width, group.width), divisor_at_most(threads.height, group.height),
                  divisor_at_most(threads.depth, group.depth)};
    mtl_size n = {threads.width / g.width, threads.height / g.height, threads.depth / g.depth};
    ((void (*)(id, SEL, mtl_size, mtl_size))objc_msgSend)(self, sel_registerName("dispatchThreadgroups:threadsPerThreadgroup:"), n, g);
}

static void hook_draws(Class device)
{
    static const char *const CLASSES[] = {"AGXA9FamilyRenderContext", "AGXA9FamilySampledRenderContext"};
    SEL draw = sel_registerName("drawPrimitives:vertexStart:vertexCount:instanceCount:baseInstance:");
    SEL indexed = sel_registerName("drawIndexedPrimitives:indexCount:indexType:indexBuffer:indexBufferOffset:instanceCount:baseVertex:baseInstance:");
    unsigned used = 0;
    for (unsigned i = 0; i < sizeof CLASSES / sizeof *CLASSES && used < MAX_DRAW_CLASSES; i++) {
        Class cls = objc_getClass(CLASSES[i]);
        if (!cls)
            continue;
        draw_orig[used].cls = cls;
        if (defines(cls, draw)) {
            Method m = class_getInstanceMethod(cls, draw);
            draw_orig[used].draw = method_getImplementation(m);
            method_setImplementation(m, (IMP)draw_base);
        }
        if (defines(cls, indexed)) {
            Method m = class_getInstanceMethod(cls, indexed);
            draw_orig[used].indexed = method_getImplementation(m);
            method_setImplementation(m, (IMP)draw_indexed_base);
        }
        used++;
    }
    const char *image = device ? class_getImageName(device) : 0;
    unsigned count = 0;
    const char **names = image ? objc_copyClassNamesForImage(image, &count) : 0;
    SEL threads = sel_registerName("dispatchThreads:threadsPerThreadgroup:");
    for (unsigned i = 0; i < count; i++) {
        Class cls = objc_getClass(names[i]);
        if (cls && defines(cls, threads))
            method_setImplementation(class_getInstanceMethod(cls, threads), (IMP)dispatch_threads);
    }
    free(names);
    Class encoders[MAX_DRAW_CLASSES];
    for (unsigned i = 0; i < used; i++)
        encoders[i] = draw_orig[i].cls;
    vb_install(encoders, used, device);
}

enum { STORE_STORE = 1, STORE_UNKNOWN = 4, DEPTH_BIT = 8, STENCIL_BIT = 9 };
static IMP render_encoder_orig;
static struct { IMP color, depth, stencil; } store_orig[MAX_DRAW_CLASSES];
static char forced_store_key;

static id attachment(id desc, unsigned bit)
{
    if (bit >= DEPTH_BIT)
        return ((id (*)(id, SEL))objc_msgSend)(desc, sel_registerName(bit == DEPTH_BIT ? "depthAttachment" : "stencilAttachment"));
    id colors = ((id (*)(id, SEL))objc_msgSend)(desc, sel_registerName("colorAttachments"));
    return ((id (*)(id, SEL, uint64_t))objc_msgSend)(colors, sel_registerName("objectAtIndexedSubscript:"), bit);
}

static id render_encoder(id self, SEL cmd, id desc)
{
    id copy = 0;
    uintptr_t forced = 0;
    for (unsigned bit = 0; desc && bit <= STENCIL_BIT; bit++) {
        id a = attachment(desc, bit);
        if (((uint64_t (*)(id, SEL))objc_msgSend)(a, sel_registerName("storeAction")) != STORE_UNKNOWN)
            continue;
        id texture = ((id (*)(id, SEL))objc_msgSend)(a, sel_registerName("texture"));
        if (!texture || ((uint64_t (*)(id, SEL))objc_msgSend)(texture, sel_registerName("sampleCount")) <= 1 ||
            ((id (*)(id, SEL))objc_msgSend)(a, sel_registerName("resolveTexture")))
            continue;
        if (!copy)
            copy = ((id (*)(id, SEL))objc_msgSend)(desc, sel_registerName("copy"));
        ((void (*)(id, SEL, uint64_t))objc_msgSend)(attachment(copy, bit), sel_registerName("setStoreAction:"), STORE_STORE);
        forced |= 1u << bit;
    }
    id encoder = ((id (*)(id, SEL, id))render_encoder_orig)(self, cmd, copy ? copy : desc);
    if (copy)
        ((void (*)(id, SEL))objc_msgSend)(copy, sel_registerName("release"));
    if (encoder && forced) {
        id mask = ((id (*)(id, SEL, uint64_t))objc_msgSend)((id)objc_getClass("NSNumber"),
                                                            sel_registerName("numberWithUnsignedLongLong:"), forced);
        objc_setAssociatedObject(encoder, &forced_store_key, mask, OBJC_ASSOCIATION_RETAIN);
    }
    return encoder;
}

static int store_forced(id encoder, uint64_t bit)
{
    id mask = objc_getAssociatedObject(encoder, &forced_store_key);
    return mask && bit <= STENCIL_BIT &&
           (((uint64_t (*)(id, SEL))objc_msgSend)(mask, sel_registerName("unsignedLongLongValue")) >> bit & 1);
}

#define STORE_HOOKS(N) \
static void color_store_##N(id self, SEL cmd, uint64_t action, uint64_t index) \
{ \
    if (!store_forced(self, index)) \
        ((void (*)(id, SEL, uint64_t, uint64_t))store_orig[N].color)(self, cmd, action, index); \
} \
static void depth_store_##N(id self, SEL cmd, uint64_t action) \
{ \
    if (!store_forced(self, DEPTH_BIT)) \
        ((void (*)(id, SEL, uint64_t))store_orig[N].depth)(self, cmd, action); \
} \
static void stencil_store_##N(id self, SEL cmd, uint64_t action) \
{ \
    if (!store_forced(self, STENCIL_BIT)) \
        ((void (*)(id, SEL, uint64_t))store_orig[N].stencil)(self, cmd, action); \
}
STORE_HOOKS(0)
STORE_HOOKS(1)

enum { VS_UBO_BASE = 18, FS_UBO_BASE = 2, LEGACY_UNIFORMS = 12, ARGUMENT_BUFFER = 0 };
static IMP pipeline_reflection_orig;

static const char *argument_name(id argument)
{
    id name = ((id (*)(id, SEL))objc_msgSend)(argument, sel_registerName("name"));
    const char *text = name ? ((const char *(*)(id, SEL))objc_msgSend)(name, sel_registerName("UTF8String")) : 0;
    return text ? text : "";
}

static void name_buffers(id arguments, uint64_t base, const char *stage)
{
    uint64_t count = arguments ? ((uint64_t (*)(id, SEL))objc_msgSend)(arguments, sel_registerName("count")) : 0;
    char text[32];
    int glsl = 0;
    snprintf(text, sizeof text, "%s_uniform_buffer", stage);
    for (uint64_t i = 0; i < count && !glsl; i++)
        glsl = !strcmp(argument_name(((id (*)(id, SEL, uint64_t))objc_msgSend)(arguments, sel_registerName("objectAtIndex:"), i)), text);
    for (uint64_t i = 0; i < count; i++) {
        id argument = ((id (*)(id, SEL, uint64_t))objc_msgSend)(arguments, sel_registerName("objectAtIndex:"), i);
        uint64_t index = ((uint64_t (*)(id, SEL))objc_msgSend)(argument, sel_registerName("index"));
        if (((uint64_t (*)(id, SEL))objc_msgSend)(argument, sel_registerName("type")) != ARGUMENT_BUFFER ||
            *argument_name(argument) || (glsl ? index < base : index != LEGACY_UNIFORMS))
            continue;
        Ivar ivar = class_getInstanceVariable(object_getClass(argument), "_name");
        if (!ivar)
            return;
        if (glsl)
            snprintf(text, sizeof text, "%s_ubo_%u", stage, (unsigned)(index - base));
        id old = object_getIvar(argument, ivar);
        id fixed = ((id (*)(id, SEL, const char *))objc_msgSend)
            (((id (*)(id, SEL))objc_msgSend)((id)objc_getClass("NSString"), sel_registerName("alloc")),
             sel_registerName("initWithUTF8String:"), text);
        object_setIvar(argument, ivar, fixed);
        ((void (*)(id, SEL))objc_msgSend)(old, sel_registerName("release"));
    }
}

static id pipeline_reflection(id self, SEL cmd, id desc, uint64_t options, id *reflection, id *error)
{
    id pipeline = ((id (*)(id, SEL, id, uint64_t, id *, id *))pipeline_reflection_orig)(self, cmd, desc, options, reflection, error);
    SEL gl = sel_registerName("openGLModeEnabled");
    if (pipeline && reflection && *reflection && class_respondsToSelector(object_getClass(desc), gl) &&
        ((BOOL (*)(id, SEL))objc_msgSend)(desc, gl)) {
        name_buffers(((id (*)(id, SEL))objc_msgSend)(*reflection, sel_registerName("vertexArguments")), VS_UBO_BASE, "vs");
        name_buffers(((id (*)(id, SEL))objc_msgSend)(*reflection, sel_registerName("fragmentArguments")), FS_UBO_BASE, "fs");
    }
    return pipeline;
}

static void hook_method(Class cls, const char *name, IMP imp, IMP *orig)
{
    SEL sel = sel_registerName(name);
    if (!defines(cls, sel))
        return;
    Method m = class_getInstanceMethod(cls, sel);
    *orig = method_getImplementation(m);
    method_setImplementation(m, imp);
}

static void hook_store_actions(void)
{
    static const char *const CLASSES[] = {"AGXA9FamilyRenderContext", "AGXA9FamilySampledRenderContext"};
    const IMP hooks[][3] = {{(IMP)color_store_0, (IMP)depth_store_0, (IMP)stencil_store_0},
                            {(IMP)color_store_1, (IMP)depth_store_1, (IMP)stencil_store_1}};
    Class buffer = objc_getClass("AGXA9FamilyCommandBuffer"), base = objc_getClass(CLASSES[0]);
    SEL create = sel_registerName("renderCommandEncoderWithDescriptor:");
    if (!buffer || !base || !defines(buffer, create) || !defines(base, sel_registerName("setColorStoreAction:atIndex:")) ||
        !defines(base, sel_registerName("setDepthStoreAction:")) || !defines(base, sel_registerName("setStencilStoreAction:")))
        return;
    for (unsigned i = 0; i < 2; i++) {
        Class cls = objc_getClass(CLASSES[i]);
        if (!cls)
            continue;
        hook_method(cls, "setColorStoreAction:atIndex:", hooks[i][0], &store_orig[i].color);
        hook_method(cls, "setDepthStoreAction:", hooks[i][1], &store_orig[i].depth);
        hook_method(cls, "setStencilStoreAction:", hooks[i][2], &store_orig[i].stencil);
    }
    hook_method(buffer, "renderCommandEncoderWithDescriptor:", (IMP)render_encoder, &render_encoder_orig);
}

static BOOL no(id self, SEL _cmd) { return NO; }

static const bc_format *bc_format_of(id desc) { return bc_enabled && desc ? bc_find(bc_get(desc, "pixelFormat")) : 0; }
static id new_texture_bc(id self, SEL cmd, id desc)
{
    const bc_format *f;
    id copy = bc_descriptor(desc, &f);
    id texture = new_texture(self, cmd, copy);
    ((void (*)(id, SEL))objc_msgSend)(copy, sel_registerName("release"));
    return bc_mark(texture, f);
}

__attribute__((constructor)) static void refract_a9_gl_shim(void)
{
    /* 确保 AGXMetalA9.bundle 已加载，相关 AGXA9Family* 类已注册 */
    id dev = MTLCreateSystemDefaultDevice();
    Class cls = dev ? object_getClass(dev) : objc_getClass("AGXA9Device");
    Class fam = objc_getClass("AGXA9FamilyDevice");
    if (!fam)
        fam = cls;
    if (dev)
        ((void (*)(id, SEL))objc_msgSend)(dev, sel_registerName("release"));
    if (!fam)
        return;

    hook_draws(fam);
    hook_store_actions();

    Class texture = objc_getClass("AGXA9FamilyTexture");
    if (texture)
        class_replaceMethod(texture, sel_registerName("canGenerateMipmapLevels"), (IMP)no, "B16@0:8");

    Class blit = objc_getClass("AGXA9FamilyBlitContext");
    bc_install(blit, texture);
    if (bc_enabled) {
        class_addMethod(fam, sel_registerName("refractDecodesBC"), (IMP)bc_decodes, "B16@0:8");
        if (cls && cls != fam)
            class_addMethod(cls, sel_registerName("refractDecodesBC"), (IMP)bc_decodes, "B16@0:8");
    }

    /* 沿类继承链挂上 pipeline_reflection 与 newTextureWithDescriptor: */
    Class refl_cls = (cls && defines(cls, sel_registerName("newRenderPipelineStateWithDescriptor:options:reflection:error:")))
        ? cls : fam;
    Method rm = class_getInstanceMethod(refl_cls, sel_registerName("newRenderPipelineStateWithDescriptor:options:reflection:error:"));
    if (rm) {
        pipeline_reflection_orig = method_getImplementation(rm);
        class_replaceMethod(refl_cls, method_getName(rm), (IMP)pipeline_reflection, method_getTypeEncoding(rm));
    }

    Class tex_cls = (cls && defines(cls, sel_registerName("newTextureWithDescriptor:"))) ? cls : fam;
    Method tm = class_getInstanceMethod(tex_cls, sel_registerName("newTextureWithDescriptor:"));
    if (tm) {
        new_texture_orig = method_getImplementation(tm);
        class_replaceMethod(tex_cls, method_getName(tm), (IMP)new_texture, method_getTypeEncoding(tm));
    }
}
