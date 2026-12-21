option casemap:none
.code
BankerCapacityGate PROC
    pushfq
    push r10
    push r11
    mov r11, 0A173B8469012CDEFh
    cmp qword ptr [r11], 1
    jne original
    cmp qword ptr [r11+8], 1
    jne original
    test rcx, rcx
    jz original
    cmp qword ptr [rcx+10h], 0
    je original
    cmp byte ptr [rcx+220h], 0
    je original
    cmp dword ptr [rcx+2A4h], 1
    ja original
    mov r10, qword ptr [rcx+0F0h]
    test r10, r10
    jz original
    cmp qword ptr [r10+10h], 0
    je original
    cmp qword ptr [r10+78h], rcx
    jne original
    cmp dword ptr [r10+54h], 7FFFFFFFh
    jne original
    pop r11
    pop r10
    popfq
    mov eax, 0
    ret
original:
    pop r11
    pop r10
    popfq
    db 0FFh, 025h, 0, 0, 0, 0
    dq 0B284C9570123DEF0h
BankerCapacityGate ENDP
END
