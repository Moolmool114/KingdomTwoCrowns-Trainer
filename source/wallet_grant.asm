; Win64, RCX=context. No absolute addresses or external relocations.
; 00..48: ten input qwords. 50: required live Kingdom pointer slot (core-owned).
; 58: skip the 35-item Crownwatch budget only when explicitly set to 1.
; 60: core-owned capacity state for a verified expanded wallet, or zero.
; A0..B8: status, before, after, sync. C0..D8: phase, total items, capacity,
; coins plus gems before the grant. 100+: typed arguments/private scratch.
.code
WalletGrant PROC
    push rbx
    push rsi
    push rdi
    push r12
    push r13
    push r14
    push r15
    sub rsp,20h
    mov rbx,rcx
    mov qword ptr [rbx+0A0h],-3
    mov qword ptr [rbx+0A8h],-1
    mov qword ptr [rbx+0B0h],-1
    mov qword ptr [rbx+0B8h],0
    mov qword ptr [rbx+0C0h],1         ; validating the request and its owner
    mov qword ptr [rbx+0C8h],-1
    mov qword ptr [rbx+0D0h],-1
    mov qword ptr [rbx+0D8h],-1
    mov r12,[rbx]
    mov r13,[rbx+10h]
    mov r14,[rbx+48h]
    mov rsi,[rbx+30h]
    mov rdi,[rbx+38h]
    cmp rsi,1
    ja grant_done
    cmp rdi,1
    jb grant_done
    cmp rdi,256
    ja grant_done
    cmp qword ptr [rbx+58h],1
    ja grant_done
    cmp qword ptr [rbx+20h],0
    je grant_done
    cmp qword ptr [rbx+28h],0
    je grant_done
    cmp qword ptr [rbx+40h],0
    je grant_done
    call grant_validate
    test eax,eax
    jz grant_done
    mov qword ptr [rbx+0C0h],2         ; could not read the original balance
    call grant_scan
    jc grant_done
    mov r15,rax
    mov [rbx+0A8h],rax
    mov [rbx+0B0h],rax
    mov [rbx+0C8h],rdx
    mov ecx,[r13+54h]
    mov [rbx+0D0h],rcx
    mov rcx,[rbx+138h]
    mov [rbx+0D8h],rcx
    mov qword ptr [rbx+0C0h],3         ; integer limit
    add rax,rdi
    cmp rax,7FFFFFFFh
    ja grant_full
    add rdx,rdi
    mov ecx,[r13+54h]
    cmp rdx,rcx
    mov qword ptr [rbx+0C0h],4         ; game wallet capacity
    ja grant_full
    ; Trainer's conservative grant budget, not the game's real bag maximum.
    ; Only Coins/Gems count here; special currencies still count above.
    cmp qword ptr [rbx+58h],1
    je grant_apply
    mov rax,[rbx+138h]
    add rax,rdi
    cmp rax,35
    mov qword ptr [rbx+0C0h],5         ; Crownwatch coin and gem safety budget
    ja grant_full
grant_apply:
    mov dword ptr [rbx+100h],esi
    mov dword ptr [rbx+104h],edi
    lea rax,[rbx+100h]
    mov [rbx+108h],rax
    lea rax,[rbx+104h]
    mov [rbx+110h],rax
    mov qword ptr [rbx+118h],0
    mov qword ptr [rbx+0A0h],-5
    mov rcx,[rbx+20h]
    mov rdx,r13
    lea r8,[rbx+108h]
    lea r9,[rbx+118h]
    call qword ptr [rbx+40h]
    mov qword ptr [rbx+0C0h],6         ; owner or scene changed after AddCurrency
    call grant_validate
    test eax,eax
    jz grant_unknown
    mov qword ptr [rbx+0C0h],7         ; resulting balance unreadable
    call grant_scan
    jc grant_unknown
    mov [rbx+0B0h],rax
    cmp qword ptr [rbx+118h],0
    mov qword ptr [rbx+0C0h],8         ; AddCurrency threw an exception
    jne grant_done
    add r15,rdi
    cmp rax,r15
    mov qword ptr [rbx+0C0h],9         ; resulting amount differs from the request
    jne grant_done
    mov qword ptr [rbx+0A0h],1
    ; Do not retry Add when the sender fails or changes scene/ownership.
    mov qword ptr [rbx+118h],0
    mov rcx,[rbx+28h]
    mov rdx,r12
    lea r8,[rbx+108h]
    lea r9,[rbx+118h]
    call qword ptr [rbx+40h]
    cmp qword ptr [rbx+118h],0
    mov qword ptr [rbx+0C0h],10        ; SendWalletCurrencyCount threw an exception
    jne grant_done
    call grant_validate
    test eax,eax
    mov qword ptr [rbx+0C0h],11        ; owner or scene changed during the send
    jz grant_done
    mov qword ptr [rbx+0B8h],1
    mov qword ptr [rbx+0C0h],12        ; local receipt and send call both completed
    jmp grant_done
grant_unknown:
    mov qword ptr [rbx+0B0h],-1
    jmp grant_done
grant_full:
    mov qword ptr [rbx+0A0h],-4
grant_done:
    mov rax,[rbx+0A0h]
    add rsp,20h
    pop r15
    pop r14
    pop r13
    pop r12
    pop rdi
    pop rsi
    pop rbx
    ret

grant_validate:
    xor eax,eax
    test r12,r12
    jz validate_end
    test r13,r13
    jz validate_end
    test r14,r14
    jz validate_end
    mov rdx,[rbx+50h]
    test rdx,rdx
    jz validate_end
    cmp [rdx],r14
    jne validate_end
validate_slots:
    cmp [r14+80h],r12
    je validate_player
    cmp [r14+88h],r12
    jne validate_end
validate_player:
    mov rdx,[rbx+8]
    test rdx,rdx
    jz validate_end
    cmp [r12+10h],rdx
    jne validate_end
    cmp byte ptr [r12+220h],0
    je validate_end
    cmp [r12+0F0h],r13
    jne validate_end
    mov rdx,[rbx+18h]
    test rdx,rdx
    jz validate_end
    cmp [r13+10h],rdx
    jne validate_end
    cmp [r13+78h],r12
    jne validate_end
    mov edx,[r13+54h]
    mov r9,[rbx+60h]
    test r9,r9
    jz validate_capacity_limit
    cmp byte ptr [r9+30h],1
    jne validate_end
    cmp edx,7FFFFFFFh
    jne validate_end
    mov edx,[r12+2A4h]
    cmp edx,1
    ja validate_end
    cmp [r9+rdx*8],r13
    jne validate_end
    mov rcx,[r13+10h]
    cmp [r9+rdx*8+10h],rcx
    jne validate_end
    mov edx,[r9+rdx*4+20h]
validate_capacity_limit:
    dec edx
    cmp edx,999999
    ja validate_end
    inc eax
validate_end:
    ret

; RAX=selected balance, RDX=all-currency total, CF=invalid layout.
grant_scan:
    mov qword ptr [rbx+120h],0
    mov qword ptr [rbx+128h],0
    mov dword ptr [rbx+130h],0
    mov qword ptr [rbx+138h],0
    mov rcx,[r13+60h]
    test rcx,rcx
    jz scan_fail
    mov rcx,[rcx+30h]
    test rcx,rcx
    jz scan_fail
    mov r8d,[rcx+20h]
    cmp r8d,128
    ja scan_fail
    mov rcx,[rcx+18h]
    test r8d,r8d
    jz scan_end
    test rcx,rcx
    jz scan_fail
    mov rax,[rcx+18h]
    cmp rax,r8
    jb scan_fail
    cmp rax,4096
    ja scan_fail
    add rcx,20h
scan_loop:
    cmp dword ptr [rcx],0
    jl scan_next
    mov r9d,[rcx+8]
    cmp r9d,7
    ja scan_fail
    ; Register bit test avoids shift-by-CL clobbering the entry pointer.
    bts dword ptr [rbx+130h],r9d
    jc scan_fail
    mov eax,[rcx+0Ch]
    test eax,eax
    js scan_fail
    add [rbx+128h],rax
    cmp r9d,1
    ja scan_selected
    add [rbx+138h],rax
scan_selected:
    cmp r9d,esi
    jne scan_next
    mov [rbx+120h],rax
scan_next:
    add rcx,10h
    dec r8d
    jnz scan_loop
scan_end:
    mov rax,[rbx+120h]
    mov rdx,[rbx+128h]
    clc
    ret
scan_fail:
    stc
    ret
WalletGrant ENDP
END
