option casemap:none
.code
; rcx: typed IL2CPP command context. Executes both calls in the same game frame.
BuildingSwap PROC
    push rbx
    sub rsp,20h
    mov rbx,rcx
    mov rdx,[rbx+18h]
    test rdx,rdx
    jz rejected
    mov rax,[rdx]
    cmp rax,[rbx+20h]
    jne rejected
    mov rax,[rdx+10h]
    cmp rax,[rbx+28h]
    jne rejected
    test rax,rax
    jz rejected
    mov rax,[rdx+150h]
    cmp rax,[rbx+78h]
    jne rejected
    mov dword ptr [rbx+58h],1
    mov rcx,[rbx+8]
    lea r8,[rbx+40h]
    lea r9,[rbx+50h]
    call qword ptr [rbx]
    cmp qword ptr [rbx+50h],0
    jne rollback
    mov dword ptr [rbx+58h],2
    mov rcx,[rbx+10h]
    mov rdx,[rbx+18h]
    xor r8d,r8d
    lea r9,[rbx+50h]
    call qword ptr [rbx]
    cmp qword ptr [rbx+50h],0
    jne rollback
    mov dword ptr [rbx+58h],3
    mov eax,1
    jmp done
rollback:
    ; Use IL2CPP's field setter/write barrier, including a null max-tier link.
    mov qword ptr [rbx+50h],0
    mov rcx,[rbx+18h]
    mov rdx,[rbx+68h]
    lea r8,[rbx+78h]
    call qword ptr [rbx+70h]
failed:
    mov dword ptr [rbx+58h],-2
    xor eax,eax
    jmp done
rejected:
    mov dword ptr [rbx+58h],-1
    xor eax,eax
done:
    add rsp,20h
    pop rbx
    ret
BuildingSwap ENDP
END
