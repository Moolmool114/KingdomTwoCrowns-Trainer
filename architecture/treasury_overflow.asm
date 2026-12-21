; Called in place of Player.CurrencyFell only by CurrencyBag.CurrencyFell.
; Coin-only atomic transfer, on Unity's own thread. All rejects tail-call the
; original player callback, preserving physical spills and gem behaviour.
.code
TreasuryOverflow proc
    push rbx
    push rsi
    push rdi
    mov r10, 1111222233334444h ; context address, replaced by host
    cmp dword ptr [r10], 1
    jne Reject
    test edx, edx
    jne Reject
    cmp rcx, qword ptr [r10+20h]
    jne Reject
    mov rax, qword ptr [rcx+10h]
    test rax, rax
    jz Reject
    cmp rax, qword ptr [r10+28h]
    jne Reject
    cmp byte ptr [rcx+220h], 0
    je Reject
    mov rsi, qword ptr [rcx+0F0h]
    cmp rsi, qword ptr [r10+30h]
    jne Reject
    test rsi, rsi
    jz Reject
    mov rax, qword ptr [rsi+10h]
    test rax, rax
    jz Reject
    cmp rax, qword ptr [r10+38h]
    jne Reject
    cmp qword ptr [rsi+78h], rcx
    jne Reject
    mov rax, qword ptr [r10+08h] ; Managers static fields, live singleton
    test rax, rax
    jz Reject
    mov rax, qword ptr [rax]
    cmp rax, qword ptr [r10+40h]
    jne Reject
    test rax, rax
    jz Reject
    mov rax, qword ptr [rax+58h]
    cmp rax, qword ptr [r10+48h]
    jne Reject
    test rax, rax
    jz Reject
    cmp qword ptr [rax+80h], rcx
    jne Reject
    mov r11, qword ptr [r10+58h] ; actual COOP_ENABLED, not P2's local flag
    test r11, r11
    jz Reject
    cmp byte ptr [r11], 0
    jne Reject
    mov rdi, qword ptr [r10+10h]
    test rdi, rdi
    jz Reject
    mov r11, qword ptr [rax+1C0h]
    test r11, r11
    jz BankIdentity
    cmp r11, rdi
    jne Reject
BankIdentity:
    mov rax, qword ptr [rdi+10h]
    test rax, rax
    jz Reject
    cmp rax, qword ptr [r10+18h]
    jne Reject
    cmp dword ptr [rdi+0B0h], 0
    jl Reject
    cmp dword ptr [rdi+0B0h], 99999999
    jge Reject
    mov rax, qword ptr [rsi+60h]
    test rax, rax
    jz Reject
    mov rax, qword ptr [rax+30h]
    test rax, rax
    jz Reject
    mov r9d, dword ptr [rax+20h]
    cmp r9d, 1
    jl Reject
    cmp r9d, 128
    jg Reject
    mov rbx, qword ptr [rax+18h]
    test rbx, rbx
    jz Reject
    add rbx, 20h
FindCoin:
    cmp dword ptr [rbx], 0
    jl NextEntry
    cmp dword ptr [rbx+8], 0
    jne NextEntry
    cmp dword ptr [rbx+0Ch], 1
    jl Reject
    cmp dword ptr [rbx+0Ch], 99999999
    jg Reject
    ; Both balance mutations commit together with no calls/re-entrancy between.
    dec dword ptr [rbx+0Ch]
    inc dword ptr [rdi+0B0h]
    inc qword ptr [r10+50h]
    pop rdi
    pop rsi
    pop rbx
    ret
NextEntry:
    add rbx, 10h
    dec r9d
    jnz FindCoin
Reject:
    pop rdi
    pop rsi
    pop rbx
    mov r11, 5555666677778888h ; original Player.CurrencyFell
    jmp r11
TreasuryOverflow endp
end
