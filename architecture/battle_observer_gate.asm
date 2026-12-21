; Commit-point observer. Runs wholly inside the target process; no DLL callback.
; It preserves all GPRs, RFLAGS and SIMD state (the latter is never touched).
; Saved-frame offsets: r15=0,r14=8,r13=16,r12=24,r11=32,r10=40,r9=48,
; r8=56,rdi=64,rsi=72,rbp=80,rdx=88,rcx=96,rbx=104,rax=112,flags=120.
; The interrupted stack begins at offset 128.
option casemap:none
.code
BattleObserverGate PROC
    pushfq
    push rax
    push rbx
    push rcx
    push rdx
    push rbp
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    push r12
    push r13
    push r14
    push r15
    mov r15,rsp
    cld
    mov r14,1111222233334444h
    mov r13,[r14]
    lock inc dword ptr [r13+36]
    cmp dword ptr [r13],0
    je observer_exit
    xor eax,eax
    mov ecx,1
    lock cmpxchg dword ptr [r13+32],ecx
    jne observer_busy
    cmp dword ptr [r13],0
    je observer_unlock
    ; Build in a lock-owned scratch slot. A callback with no matching begin is
    ; discarded without clearing or modifying the oldest published ring slot.
    lea r12,[r13+80h]
    mov rdi,r12
    xor eax,eax
    mov ecx,32
    rep stosq
    mov rax,[r13+8]
    mov [r12+8],rax
    rdtsc
    shl rdx,32
    or rax,rdx
    mov [r12+24],rax
    mov eax,[r14+8]
    mov [r12+88],eax
    mov eax,[r14+32]
    mov [r12+96],eax
    mov eax,gs:[48h]
    mov [r12+100],eax
    mov rax,7FC000007FC00000h
    mov qword ptr [r12+248],rax

    mov eax,[r14+12]
    call observer_resolve
    mov [r12+32],rcx
    lea rdx,[r12+104]
    mov r8d,[r12+96]
    shr r8d,1
    and r8d,1
    call observer_snapshot
    mov [r12+40],rax
    mov [r12+48],r9
    mov eax,[r14+16]
    call observer_resolve
    mov [r12+56],rcx
    lea rdx,[r12+152]
    mov r8d,[r12+96]
    shr r8d,2
    and r8d,1
    call observer_snapshot
    mov [r12+64],rax
    mov [r12+72],r9
    mov eax,[r14+20]
    call observer_resolve
    lea rdx,[r12+200]
    mov r8d,[r12+96]
    shr r8d,7
    and r8d,1
    call observer_snapshot
    mov [r12+80],rax
    movzx eax,word ptr [r14+24]
    cmp ax,0FFFFh
    je observer_constant_amount
    mov eax,[r15+rax]
    jmp observer_amount_ready
observer_constant_amount:
    mov eax,[r14+28]
observer_amount_ready:
    mov [r12+92],eax
    movsx rax,word ptr [r14+36]
    test eax,eax
    js observer_currency_ready
    movzx eax,byte ptr [r15+rax]
    shl eax,16
    or [r12+96],eax
observer_currency_ready:
    cmp dword ptr [r12+88],2
    jne observer_tls
    movzx eax,word ptr [r14+26]
    mov rax,[r15+rax+128]
    cmp rax,[r14+48]
    jne observer_tls
    or dword ptr [r12+96],32

observer_tls:
    mov r10d,[r12+100]
    mov r11d,r10d
    shr r11d,2
    and r11d,63
    mov ecx,64
observer_tls_probe:
    mov ebx,r11d
    shl rbx,9
    lea rbx,[r13+rbx+86000h]
    mov eax,[rbx]
    cmp eax,r10d
    je observer_tls_found
    test eax,eax
    je observer_tls_claim
    inc r11d
    and r11d,63
    dec ecx
    jnz observer_tls_probe
    xor ebx,ebx
    lock inc qword ptr [r13+24]
    jmp observer_context_ready
observer_tls_claim:
    mov [rbx],r10d
observer_tls_found:
    mov rax,[r13+8]
    cmp rax,[rbx+8]
    je observer_tls_epoch_ready
    mov [rbx+8],rax
    mov dword ptr [rbx+4],0
    mov qword ptr [rbx+16],0
    mov qword ptr [rbx+40],0
    mov qword ptr [rbx+48],0
observer_tls_epoch_ready:
    lea rsi,[r15+128]
    cmp byte ptr [r14+40],0
    jne observer_damage_frame_ready
    mov rsi,[r15+80]
observer_damage_frame_ready:
    mov eax,[r12+88]
    cmp eax,1
    je observer_hit_begin
    cmp eax,10
    je observer_hit_begin
    cmp eax,8
    je observer_hit_end
    cmp eax,11
    je observer_hit_end
    cmp eax,3
    je observer_death
    cmp eax,2
    je observer_child
    cmp eax,4
    je observer_child
    cmp eax,5
    je observer_child
    jmp observer_context_ready
observer_hit_begin:
    mov r10,rsi
    cmp dword ptr [r12+88],10
    jne observer_begin_frame_ready
    lea r10,[r15+128]
observer_begin_frame_ready:
    mov rax,[rbx+48]
    test rax,rax
    jz observer_prune_context
    cmp rax,r10
    ja observer_context_overflow_keep
    mov qword ptr [rbx+48],0
observer_prune_context:
    mov eax,[rbx+4]
    test eax,eax
    jz observer_push_context
    dec eax
    imul rax,48
    lea r11,[rbx+rax+40h]
    cmp [r11],r10
    ja observer_push_context
    dec dword ptr [rbx+4]
    jmp observer_prune_context
observer_push_context:
    mov eax,[rbx+4]
    cmp eax,8
    jae observer_context_overflow
    imul rax,48
    lea r11,[rbx+rax+40h]
    mov [r11],r10
    mov rax,[r12+40]
    mov [r11+8],rax
    mov [r11+32],rax
    mov rax,[r12+80]
    mov [r11+16],rax
    mov rax,[r13+16]
    inc rax
    mov [r11+24],rax
    mov eax,[r12+96]
    and eax,256
    mov [r11+40],eax
    inc dword ptr [rbx+4]
    jmp observer_context_ready
observer_context_overflow:
    mov [rbx+48],r10
observer_context_overflow_keep:
    lock inc qword ptr [r13+24]
    jmp observer_context_ready
observer_hit_end:
    mov qword ptr [rbx+16],0
    mov qword ptr [rbx+40],0
    mov r10,rsi
    cmp dword ptr [r12+88],11
    jne observer_end_frame_ready
    lea r10,[r15+128]
observer_end_frame_ready:
    mov rax,[rbx+48]
    test rax,rax
    jz observer_hit_end_context
    cmp rax,r10
    jne observer_unlock
    mov qword ptr [rbx+48],0
    jmp observer_unlock
observer_hit_end_context:
    mov eax,[rbx+4]
    test eax,eax
    jz observer_unlock
    dec eax
    imul rax,48
    lea r11,[rbx+rax+40h]
    cmp r10,[r11]
    jne observer_unlock
    mov rax,[r12+40]
    cmp rax,[r11+8]
    jne observer_unlock
    cmp dword ptr [r12+88],11
    jne observer_close_damage
    test dword ptr [r11+40],256
    jz observer_unlock
    dec dword ptr [rbx+4]
    cmp qword ptr [r12+64],0
    je observer_unlock
    mov rax,[r11+24]
    mov [r12+16],rax
    or dword ptr [r12+96],17
    jmp observer_context_ready
observer_close_damage:
    test dword ptr [r11+40],256
    jnz observer_unlock
    ; On 2.5.2 the join also serves the dead-HP and no-delegate paths. The
    ; spill is filled with CC in the former case and zero in the latter.
    movsx rax,word ptr [r14+38]
    test eax,eax
    js observer_close_damage_callback
    mov rax,[r15+rax]
    cmp rax,10000h
    jb observer_abandon_damage
    mov rcx,00007FFFFFFEFFFFh
    cmp rax,rcx
    ja observer_abandon_damage
observer_close_damage_callback:
    mov rax,[r11]
    mov [rbx+16],rax
    mov rax,[r11+8]
    mov [rbx+24],rax
    mov rax,[r11+16]
    mov [rbx+32],rax
    mov rax,[r11+24]
    mov [rbx+40],rax
    mov [r12+16],rax
    or dword ptr [r12+96],17
    dec dword ptr [rbx+4]
    jmp observer_context_ready
observer_abandon_damage:
    dec dword ptr [rbx+4]
    lock inc qword ptr [r13+24]
    jmp observer_unlock
observer_death:
    cmp rsi,[rbx+16]
    jne observer_context_ready
    mov rax,[r12+40]
    cmp rax,[rbx+24]
    jne observer_context_ready
    mov rax,[rbx+40]
    mov [r12+16],rax
    or dword ptr [r12+96],1
    jmp observer_context_ready
observer_child:
    cmp qword ptr [rbx+48],0
    jne observer_context_ready
    mov eax,[rbx+4]
    test eax,eax
    jz observer_context_ready
    dec eax
    imul rax,48
    lea r11,[rbx+rax+40h]
    mov rax,[r12+40]
    cmp rax,[r11+32]
    jne observer_context_ready
    mov rax,[r11+24]
    mov [r12+16],rax
    mov rax,[r11+16]
    mov [r12+80],rax
    or dword ptr [r12+96],1
    test dword ptr [r11+40],256
    jz observer_context_ready
    or dword ptr [r12+96],256
    cmp dword ptr [r12+88],2
    jne observer_context_ready
    mov rax,[r12+64]
    test rax,rax
    jz observer_context_ready
    mov [r11+32],rax
observer_context_ready:
    mov rax,[r13+16]
    inc rax
    mov r10,rax
    dec eax
    and eax,2047
    lea rbp,[r13+rax*8+81000h]
    mov qword ptr [rbp],0
    shl eax,8
    lea rdi,[r13+rax+1000h]
    mov rsi,r12
    mov ecx,32
    rep movsq
    mov [rbp],r10
    mov [rdi-256],r10
    mov [r13+16],r10
observer_unlock:
    mov dword ptr [r13+32],0
    jmp observer_exit
observer_busy:
    lock inc qword ptr [r13+24]
observer_exit:
    lock dec dword ptr [r13+36]
    pop r15
    pop r14
    pop r13
    pop r12
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rbp
    pop rdx
    pop rcx
    pop rbx
    pop rax
    popfq
    db 0FFh,025h,0,0,0,0
    dq 5555666677778888h

; Descriptor is two uint16s: saved GPR or original stack offset, optional member offset.
observer_resolve:
    movzx ecx,ax
    cmp cx,0FFFFh
    je observer_resolve_null
    mov rcx,[r15+rcx]
    shr eax,16
    cmp ax,0FFFFh
    je observer_resolve_done
    cmp rcx,10000h
    jb observer_resolve_null
    mov rdx,00007FFFFFFEFFFFh
    cmp rcx,rdx
    ja observer_resolve_null
    mov rcx,[rcx+rax]
observer_resolve_done:
    ret
observer_resolve_null:
    xor ecx,ecx
    ret

; RCX managed object, RDX 48-byte output, R8d is GameObject.
; RAX native GameObject, R9 klass. Never invokes managed/game code.
observer_snapshot:
    xor eax,eax
    xor r9d,r9d
    cmp rcx,10000h
    jb observer_snapshot_done
    mov r10,00007FFFFFFEFFFFh
    cmp rcx,r10
    ja observer_snapshot_done
    mov r9,[rcx]
    mov rax,[rcx+10h]
    cmp rax,10000h
    jb observer_snapshot_null
    cmp rax,r10
    ja observer_snapshot_null
    test r8d,r8d
    jnz observer_snapshot_go
    mov rax,[rax+20h]
observer_snapshot_go:
    cmp rax,10000h
    jb observer_snapshot_null
    cmp rax,r10
    ja observer_snapshot_null
    mov rcx,[rax+50h]
    cmp rcx,10000h
    jb observer_snapshot_done
    cmp rcx,r10
    ja observer_snapshot_done
    xor r8d,r8d
observer_snapshot_copy:
    mov r11b,[rcx+r8]
    mov [rdx+r8],r11b
    test r11b,r11b
    jz observer_snapshot_done
    inc r8d
    cmp r8d,47
    jb observer_snapshot_copy
    mov byte ptr [rdx+47],0
observer_snapshot_done:
    ret
observer_snapshot_null:
    xor eax,eax
    ret
BattleObserverGate ENDP
END
