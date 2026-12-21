option casemap:none

SaveState MACRO
    pushfq
    push rax
    push rcx
    push rdx
    push r8
    push r9
    push r10
    push r11
    push rbx
    push rsi
    sub rsp, 0B8h
    movdqu xmmword ptr [rsp+30h], xmm0
    movdqu xmmword ptr [rsp+40h], xmm1
    movdqu xmmword ptr [rsp+50h], xmm2
    movdqu xmmword ptr [rsp+60h], xmm3
    movdqu xmmword ptr [rsp+70h], xmm4
    movdqu xmmword ptr [rsp+80h], xmm5
    mov rbx, rcx
ENDM
RestoreState MACRO
    movdqu xmm0, xmmword ptr [rsp+30h]
    movdqu xmm1, xmmword ptr [rsp+40h]
    movdqu xmm2, xmmword ptr [rsp+50h]
    movdqu xmm3, xmmword ptr [rsp+60h]
    movdqu xmm4, xmmword ptr [rsp+70h]
    movdqu xmm5, xmmword ptr [rsp+80h]
    add rsp, 0B8h
    pop rsi
    pop rbx
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdx
    pop rcx
    pop rax
    popfq
ENDM
.code
CampRuleGate PROC
    SaveState
    mov rsi, 01111222233334444h
    cmp qword ptr [rsi], 1
    jne camp_original
    mov rcx, rbx
    mov rdx, qword ptr [rsi+8]
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+20h]
    call qword ptr [rsi+18h]
    test al, al
    jnz camp_keep
    mov rcx, rbx
    mov rdx, qword ptr [rsi+10h]
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+20h]
    call qword ptr [rsi+18h]
    test al, al
    jnz camp_keep
camp_original:
    RestoreState
    db 0FFh, 025h, 0, 0, 0, 0
    dq 05555666677778888h
camp_keep:
    RestoreState
    ret
CampRuleGate ENDP

DamageRuleGate PROC
    SaveState
    mov rsi, 09999AAAABBBBCCCCh
    cmp qword ptr [rsi], 1
    jne damage_original
    cmp qword ptr [rsi+68h], 0
    jne fire_source
    cmp edx, 4
    jne damage_original
    jmp friendly_target
fire_source:
    cmp edx, 200h
    jne damage_original
    ; RDI is the original DamagingArea.OnTriggerEnter2D owner, not target.
    mov rcx, rdi
    xor edx, edx
    call qword ptr [rsi+40h]
    test rax, rax
    jz damage_original
    mov rcx, rax
    mov rdx, qword ptr [rsi+50h]
    call qword ptr [rsi+48h]
    test rax, rax
    jz damage_original
    mov qword ptr [rsp+98h], rax
    mov dword ptr [rsp+0A0h], 0
    mov r10, qword ptr [rsi+58h]
read_fire_prefab:
    mov rax, qword ptr [rax+r10]
    test rax, rax
    jz second_fire_prefab
    mov r11, qword ptr [rsi+60h]
    test r11, r11
    jz damage_original
    mov ecx, dword ptr [r11]
    cmp ecx, 32
    ja damage_original
    xor edx, edx
find_fire_prefab:
    cmp edx, ecx
    jae second_fire_prefab
    cmp rax, qword ptr [r11+rdx*8+8]
    je friendly_target
    inc edx
    jmp find_fire_prefab
second_fire_prefab:
    cmp dword ptr [rsp+0A0h], 0
    jne damage_original
    mov dword ptr [rsp+0A0h], 1
    mov r10, qword ptr [rsi+78h]
    test r10, r10
    jz damage_original
    mov rax, qword ptr [rsp+98h]
    jmp read_fire_prefab
friendly_target:
    ; Enemy is a concrete MonoBehaviour base: converted/plague units pass through.
    mov rcx, rbx
    mov rdx, qword ptr [rsi+18h]
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+10h]
    call qword ptr [rsi+8]
    test al, al
    jnz damage_original
    mov dword ptr [rsp+28h], 0
find_friendly:
    mov eax, dword ptr [rsp+28h]
    cmp eax, dword ptr [rsi+70h]
    jae damage_original
    cmp eax, 16
    jae damage_original
    mov rdx, qword ptr [rsi+rax*8+80h]
    test rdx, rdx
    jz damage_original
    mov rcx, rbx
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+10h]
    call qword ptr [rsi+8]
    test al, al
    jnz damage_protected
    inc dword ptr [rsp+28h]
    jmp find_friendly
damage_original:
    RestoreState
    db 0FFh, 025h, 0, 0, 0, 0
    dq 0DDDDEEEEFFFF1111h
damage_protected:
    RestoreState
    mov eax, 0
    ret
DamageRuleGate ENDP

; Only the final HP setter in ReceiveDamage is intercepted. The native setter
; still runs (including its network notification); attacks and hit events stay.
SpecialistRuleGate PROC
    SaveState
    mov rsi, 013579BDF2468ACE0h
    cmp qword ptr [rsi], 1
    jne specialist_original
    test rbx, rbx
    jz specialist_original
    cmp byte ptr [rbx+58h], 1
    jne specialist_original
    cmp byte ptr [rbx+109h], 0
    jne specialist_original
    mov eax, dword ptr [rbx+104h]
    test eax, eax
    jle specialist_original
    cmp edx, eax
    jge specialist_original
    ; Converted citizens may retain their old profession component.
    mov rcx, rbx
    mov rdx, qword ptr [rsi+28h]
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+20h]
    call qword ptr [rsi+18h]
    test al, al
    jnz specialist_original
    cmp qword ptr [rsi+8], 1
    jne specialist_berserker
    mov rcx, rbx
    mov rdx, qword ptr [rsi+30h]
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+20h]
    call qword ptr [rsi+18h]
    test al, al
    jnz specialist_protected
specialist_berserker:
    cmp qword ptr [rsi+10h], 1
    jne specialist_original
    mov rcx, rbx
    mov rdx, qword ptr [rsi+38h]
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+20h]
    call qword ptr [rsi+18h]
    test al, al
    jz specialist_original
specialist_protected:
    mov eax, dword ptr [rbx+104h]
    ; Saved RDX, not the caller's shadow space. RestoreState forwards this arg.
    mov qword ptr [rsp+0E8h], rax
specialist_original:
    RestoreState
    db 0FFh, 025h, 0, 0, 0, 0
    dq 02468ACE013579BDFh
SpecialistRuleGate ENDP

; Steam 2.5.1 DamagingArea.OnTriggerEnter2D stores DamagingArea* __this at
; caller [rsp+160h] (RDI is clobbered by frame init). After CALL (+8) and
; SaveState (+108h), __this is at [rsp+270h].
DamageRuleGate251 PROC
    SaveState
    mov rsi, 09999AAAABBBBCCCDh
    cmp qword ptr [rsi], 1
    jne damage251_original
    cmp qword ptr [rsi+68h], 0
    jne fire251_source
    cmp edx, 4
    jne damage251_original
    jmp friendly251_target
fire251_source:
    cmp edx, 200h
    jne damage251_original
    mov rcx, qword ptr [rsp+270h]
    test rcx, rcx
    jz damage251_original
    xor edx, edx
    call qword ptr [rsi+40h]
    test rax, rax
    jz damage251_original
    mov rcx, rax
    mov rdx, qword ptr [rsi+50h]
    call qword ptr [rsi+48h]
    test rax, rax
    jz damage251_original
    mov qword ptr [rsp+98h], rax
    mov dword ptr [rsp+0A0h], 0
    mov r10, qword ptr [rsi+58h]
read251_fire_prefab:
    mov rax, qword ptr [rax+r10]
    test rax, rax
    jz second251_fire_prefab
    mov r11, qword ptr [rsi+60h]
    test r11, r11
    jz damage251_original
    mov ecx, dword ptr [r11]
    cmp ecx, 32
    ja damage251_original
    xor edx, edx
find251_fire_prefab:
    cmp edx, ecx
    jae second251_fire_prefab
    cmp rax, qword ptr [r11+rdx*8+8]
    je friendly251_target
    inc edx
    jmp find251_fire_prefab
second251_fire_prefab:
    cmp dword ptr [rsp+0A0h], 0
    jne damage251_original
    mov dword ptr [rsp+0A0h], 1
    mov r10, qword ptr [rsi+78h]
    test r10, r10
    jz damage251_original
    mov rax, qword ptr [rsp+98h]
    jmp read251_fire_prefab
friendly251_target:
    mov rcx, rbx
    mov rdx, qword ptr [rsi+18h]
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+10h]
    call qword ptr [rsi+8]
    test al, al
    jnz damage251_original
    mov dword ptr [rsp+28h], 0
find251_friendly:
    mov eax, dword ptr [rsp+28h]
    cmp eax, dword ptr [rsi+70h]
    jae damage251_original
    cmp eax, 16
    jae damage251_original
    mov rdx, qword ptr [rsi+rax*8+80h]
    test rdx, rdx
    jz damage251_original
    mov rcx, rbx
    lea r8, [rsp+20h]
    mov r9, qword ptr [rsi+10h]
    call qword ptr [rsi+8]
    test al, al
    jnz damage251_protected
    inc dword ptr [rsp+28h]
    jmp find251_friendly
damage251_original:
    RestoreState
    db 0FFh, 025h, 0, 0, 0, 0
    dq 0DDDDEEEEFFFF1112h
damage251_protected:
    RestoreState
    mov eax, 0
    ret
DamageRuleGate251 ENDP
END
