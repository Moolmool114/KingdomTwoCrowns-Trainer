option casemap:none
.code
NpcSpeedGate PROC
    ; Original instruction; preserve all live registers and flags except the
    ; intended XMM7 speed scalar. No calls, timers, or writes to game objects.
    movss xmm7, dword ptr [rbx+34h]
    pushfq
    push rax
    push rcx
    push rdx
    push r10
    push r11
    mov r11, 01111222233334444h
    mov r11, qword ptr [r11]
    test r11, r11
    jz finished
    mov ecx, dword ptr [r11]
    xor edx, edx
search:
    cmp edx, ecx
    jae finished
    lea eax, [rdx+rcx]
    shr eax, 1
    mov r10d, eax
    shl r10, 4
    add r10, r11
    cmp rbx, qword ptr [r10+10h]
    je candidate
    jb lower_half
    lea edx, [rax+1]
    jmp search
lower_half:
    mov ecx, eax
    jmp search
candidate:
    mov rax, qword ptr [rbx+10h]
    test rax, rax
    jz finished
    cmp rax, qword ptr [r10+18h]
    jne finished
    mulss xmm7, dword ptr [r11+4]
finished:
    pop r11
    pop r10
    pop rdx
    pop rcx
    pop rax
    popfq
    ; RIP-relative indirect jump. Patched with the original continuation.
    db 0FFh, 025h, 0, 0, 0, 0
    dq 05555666677778888h
NpcSpeedGate ENDP
END
