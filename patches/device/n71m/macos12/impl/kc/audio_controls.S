// N71m 音频控件与音量键的挂钩跳板（C 部分见 audio_controls.c，打补丁见 kc/audio_controls.py）。

.globl _hk_spk_publish
_hk_spk_publish:
    mov x0, x19
    mov x1, x20
    bl refract_spk_publish
.globl _hk_spk_publish_orig
_hk_spk_publish_orig:
    nop
.globl _hk_spk_publish_back
_hk_spk_publish_back:
    nop

.globl _hk_spk_init
_hk_spk_init:
    mov x0, x19
    bl refract_spk_init
.globl _hk_spk_init_orig
_hk_spk_init_orig:
    nop
.globl _hk_spk_init_back
_hk_spk_init_back:
    nop

.globl _hk_streams_a
_hk_streams_a:
    mov x0, x19
    ldr x1, [sp, #0x38]
    bl refract_streams
.globl _hk_streams_a_orig
_hk_streams_a_orig:
    nop
.globl _hk_streams_a_back
_hk_streams_a_back:
    nop

.globl _hk_streams_b
_hk_streams_b:
    mov x0, x21
    mov x1, x20
    bl refract_streams
.globl _hk_streams_b_orig
_hk_streams_b_orig:
    nop
.globl _hk_streams_b_back
_hk_streams_b_back:
    nop

.globl _hk_spk_set
_hk_spk_set:
    stp x0, x1, [sp, #-0x30]!
    stp x2, x3, [sp, #0x10]
    str x30, [sp, #0x20]
    bl refract_spk_set
    ldr x30, [sp, #0x20]
    tbnz x0, #32, 1f
    ldp x2, x3, [sp, #0x10]
    ldp x0, x1, [sp], #0x30
.globl _hk_spk_set_orig
_hk_spk_set_orig:
    nop
.globl _hk_spk_set_back
_hk_spk_set_back:
    nop
1:  add sp, sp, #0x30
    mov w0, w0
    ret

.globl _hk_jack
_hk_jack:
    mov x0, x19
    bl refract_jack
.globl _hk_jack_orig
_hk_jack_orig:
    nop
.globl _hk_jack_back
_hk_jack_back:
    nop

.globl _hk_hid_pairs
_hk_hid_pairs:
    mov x1, x0
    mov x0, x19
    bl refract_usage_pairs
.globl _hk_hid_pairs_orig
_hk_hid_pairs_orig:
    nop
.globl _hk_hid_pairs_back
_hk_hid_pairs_back:
    nop
