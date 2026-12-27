// 在独立缓冲里记录前后各 800 字节，测试只看客体执行的结果。
.text
.macro snapshot delta
    stp x0, x1, [sp, #0]
    stp x2, x3, [sp, #16]
    stp x4, x5, [sp, #32]
    stp x6, x7, [sp, #48]
    stp x8, x9, [sp, #64]
    stp x10, x11, [sp, #80]
    stp x12, x13, [sp, #96]
    stp x14, x15, [sp, #112]
    stp x16, x17, [sp, #128]
    stp x18, x19, [sp, #144]
    stp x20, x21, [sp, #160]
    stp x22, x23, [sp, #176]
    stp x24, x25, [sp, #192]
    stp x26, x27, [sp, #208]
    stp x28, x29, [sp, #224]
    stp x30, xzr, [sp, #240]
    .irp n,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    str q\n, [sp, #(256 + 16 * \n)]
    .endr
    mrs x9, nzcv
    str x9, [sp, #768]
    mrs x9, fpsr
    str x9, [sp, #776]
    mrs x9, fpcr
    str x9, [sp, #784]
    sub x9, sp, #\delta
    str x9, [sp, #792]
    ldr x9, [sp, #72]
.endm

// x0 = 输出，x1 = 本次调用的标号，x2 = 模拟改写块。
.globl probe
probe:
    sub sp, sp, #256
    stp x19, x20, [sp, #0]
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x27, x28, [sp, #64]
    stp x29, x30, [sp, #80]
    stp q8, q9, [sp, #96]
    stp q10, q11, [sp, #128]
    stp q12, q13, [sp, #160]
    stp q14, q15, [sp, #192]
    str x0, [sp, #224]
    mrs x9, fpsr
    mrs x10, fpcr
    stp x9, x10, [sp, #232]
    sub sp, sp, #1600
    mov x3, x1
    mov x1, sp
    mov x0, #100
    .irp n,4,5,6,7,8,9,10,11,12,13,14,15,16,17,19,20,21,22,23,24,25,26,27,28,29,30
    mov x\n, #\n
    .endr
    .irp n,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    movi v\n\().16b, #(\n + 1)
    .endr
    mov x9, #0x400000
    msr fpcr, x9
    mov x9, #9
    msr fpsr, x9
    cmp x19, #19
    snapshot 0
    br x2

.macro site name, addend=0
    .globl \name
\name:
    stp x29, x30, [sp, #-16]!
    adr x30, dm_gate
    blr x30
    .globl \name\()_return
\name\()_return:
    ldp x29, x30, [sp], #16
    add x17, x17, #\addend
    b finished
.endm

site first
site second
site third
site nested
site minimum
site maximum
site vacant, 7
site original_obs
site stress

finished:
    add sp, sp, #800
    snapshot 800
    sub x0, sp, #800
    add sp, sp, #800
    ldr x1, [sp, #224]
    mov x2, #100
1:
    ldp x3, x4, [x0], #16
    stp x3, x4, [x1], #16
    subs x2, x2, #1
    b.ne 1b
    ldp x9, x10, [sp, #232]
    msr fpsr, x9
    msr fpcr, x10
    ldp q14, q15, [sp, #192]
    ldp q12, q13, [sp, #160]
    ldp q10, q11, [sp, #128]
    ldp q8, q9, [sp, #96]
    ldp x29, x30, [sp, #80]
    ldp x27, x28, [sp, #64]
    ldp x25, x26, [sp, #48]
    ldp x23, x24, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp, #0]
    add sp, sp, #256
    ret

// 在一个独立的小客体栈上运行测试，返回时切回调用者的栈。
.globl guest_probe
guest_probe:
    mov x9, sp
    mov sp, x1
    stp x9, x30, [sp, #-16]!
    blr x0
    ldp x9, x30, [sp]
    mov sp, x9
    ret
