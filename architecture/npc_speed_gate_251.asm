option casemap:none
.code
NpcSpeedGate251 PROC
    ; Steam 2.5.1 Mover.Update (+0xE2D): RAX holds Mover*, target scalar is XMM0.
    ; Preserve every GPR (including RAX) and RFLAGS; scale only XMM0 for friendly movers.
    movss xmm0, dword ptr [rax+34h]
    pushfq
    push rax
    push rbx
    push rcx
    push rdx
    push r10
    push r11
    mov rbx, rax
    mov r11, 01111222233334444h
    mov r11, qword ptr [r11]
    test r11, r11
    jz finished251
    mov ecx, dword ptr [r11]
    xor edx, edx
search251:
    cmp edx, ecx
    jae finished251
    lea eax, [rdx+rcx]
    shr eax, 1
    mov r10d, eax
    shl r10, 4
    add r10, r11
    cmp rbx, qword ptr [r10+10h]
    je candidate251
    jb lower_half251
    lea edx, [rax+1]
    jmp search251
lower_half251:
    mov ecx, eax
    jmp search251
candidate251:
    mov rax, qword ptr [rbx+10h]
    test rax, rax
    jz finished251
    cmp rax, qword ptr [r10+18h]
    jne finished251
    mulss xmm0, dword ptr [r11+4]
finished251:
    pop r11
    pop r10
    pop rdx
    pop rcx
    pop rbx
    pop rax
    popfq
    ; RIP-relative indirect jump. Patched with the original continuation.
    db 0FFh, 025h, 0, 0, 0, 0
    dq 05555666677778888h
NpcSpeedGate251 ENDP
END
