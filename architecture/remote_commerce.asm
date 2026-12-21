; One frame, typed il2cpp_runtime_invoke transaction. No globals or relocations.
; Payload layout is shared with basic_actions.py and remote_commerce.h.
.code
RemoteCommerce proc
    push rbx
    sub rsp,20h
    mov rbx,rcx
    mov dword ptr [rbx+0D0h],0
    mov dword ptr [rbx+0D4h],0
    mov rax,qword ptr [rbx]
    mov rdx,qword ptr [rbx+8]
    cmp qword ptr [rax+10h],rdx
    jne Invalid
    cmp byte ptr [rax+220h],0
    je Invalid
    mov rdx,qword ptr [rbx+10h]
    cmp qword ptr [rax+0F0h],rdx
    jne Invalid
    mov rax,qword ptr [rbx+18h]
    cmp qword ptr [rdx+10h],rax
    jne Invalid
    mov rax,qword ptr [rbx+20h]
    mov rdx,qword ptr [rbx+28h]
    cmp qword ptr [rax+10h],rdx
    jne Invalid
    xor ecx,ecx
    xor edx,edx
    call qword ptr [rbx+88h] ; NetworkBigBoss.HasWorldAuth, validated getter.
    test al,al
    jz NoAuthority
    mov rax,qword ptr [rbx+90h]
    cmp dword ptr [rax],0
    jne Paying
    mov rax,qword ptr [rbx+98h]
    cmp qword ptr [rax],0
    jne Paying
    mov rax,qword ptr [rbx+70h]
    test rax,rax
    jz PriceReady
    mov ecx,dword ptr [rbx+0A0h]
    cmp dword ptr [rax],ecx
    jne PriceChanged
PriceReady:
    mov rax,qword ptr [rbx+78h]
    test rax,rax
    jz ContextReady
    mov rdx,qword ptr [rbx+80h]
    cmp qword ptr [rax],rdx
    jne Invalid
ContextReady:
    ; Prepare primitive value storage and reference argument arrays.
    mov dword ptr [rbx+0E0h],0
    mov eax,dword ptr [rbx+0A0h]
    mov dword ptr [rbx+0E4h],eax
    lea rax,[rbx+0E0h]
    mov qword ptr [rbx+0E8h],rax
    mov qword ptr [rbx+0F0h],rax
    mov qword ptr [rbx+100h],rax
    lea rax,[rbx+0E4h]
    mov qword ptr [rbx+0F8h],rax
    mov rax,qword ptr [rbx]
    mov qword ptr [rbx+108h],rax
    mov qword ptr [rbx+110h],rax
    mov rax,qword ptr [rbx+80h]
    mov qword ptr [rbx+118h],rax
    mov qword ptr [rbx+120h],0
    ; GetCurrency(Coins), boxed int32.
    mov rcx,qword ptr [rbx+38h]
    mov rdx,qword ptr [rbx+10h]
    lea r8,[rbx+0E8h]
    call Invoke
    cmp qword ptr [rbx+0C0h],0
    jne BeforeError
    test rax,rax
    jz BeforeError
    mov eax,dword ptr [rax+10h]
    mov dword ptr [rbx+0C8h],eax
    mov dword ptr [rbx+0CCh],eax
    test eax,eax
    js Invalid
    ; Respect the game's own infinite-money switch as well as F3.
    mov rcx,qword ptr [rbx+68h]
    xor edx,edx
    xor r8d,r8d
    call Invoke
    cmp qword ptr [rbx+0C0h],0
    jne BeforeError
    test rax,rax
    jz BeforeError
    cmp byte ptr [rax+10h],0
    je MoneyReady
    or dword ptr [rbx+0B0h],1
MoneyReady:
    test dword ptr [rbx+0B0h],1
    jnz CanPayCheck
    mov eax,dword ptr [rbx+0C8h]
    cmp eax,dword ptr [rbx+0A0h]
    jl Insufficient
CanPayCheck:
    mov rcx,qword ptr [rbx+50h]
    test rcx,rcx
    jz CanPayReady
    mov rdx,qword ptr [rbx+20h]
    lea r8,[rbx+108h]
    call Invoke
    cmp qword ptr [rbx+0C0h],0
    jne BeforeError
    test rax,rax
    jz BeforeError
    cmp byte ptr [rax+10h],0
    je Unavailable
CanPayReady:
    mov dword ptr [rbx+0D0h],1
    mov rcx,qword ptr [rbx+60h]
    test rcx,rcx
    jz Act
    mov rdx,qword ptr [rbx+20h]
    lea r8,[rbx+110h]
    call Invoke
    cmp qword ptr [rbx+0C0h],0
    jne BeforeError
    mov dword ptr [rbx+0D0h],2
Act:
    mov dword ptr [rbx+0D0h],3
    mov rcx,qword ptr [rbx+58h]
    mov rdx,qword ptr [rbx+20h]
    xor r8d,r8d
    cmp dword ptr [rbx+0A8h],1
    jne ActionArgsReady
    lea r8,[rbx+120h] ; Beggar's pickup callback does not dereference its coin arg.
ActionArgsReady:
    call Invoke
    cmp qword ptr [rbx+0C0h],0
    jne ActionError
    mov qword ptr [rbx+0D8h],rax
    mov dword ptr [rbx+0D0h],4
    ; Restore the payable's original interacting player; no selection/camera change.
    call RestoreContext
    cmp qword ptr [rbx+0C0h],0
    jne ActionError
    test dword ptr [rbx+0B0h],1
    jnz Notify
    mov rcx,qword ptr [rbx+40h]
    mov rdx,qword ptr [rbx+10h]
    lea r8,[rbx+0F0h]
    call Invoke
    cmp qword ptr [rbx+0C0h],0
    jne BillingError
Notify:
    mov dword ptr [rbx+0D0h],5
    mov dword ptr [rbx+0D8h],0
    mov rcx,qword ptr [rbx+48h]
    mov rdx,qword ptr [rbx]
    lea r8,[rbx+100h]
    call Invoke
    cmp qword ptr [rbx+0C0h],0
    je ReadAfter
    mov dword ptr [rbx+0D8h],2
ReadAfter:
    mov rcx,qword ptr [rbx+38h]
    mov rdx,qword ptr [rbx+10h]
    lea r8,[rbx+0E8h]
    call Invoke
    cmp qword ptr [rbx+0C0h],0
    jne NotifyError
    test rax,rax
    jz NotifyError
    mov eax,dword ptr [rax+10h]
    mov dword ptr [rbx+0CCh],eax
    mov eax,1
    cmp dword ptr [rbx+0D8h],0
    je Done
    mov eax,2
    jmp Done
Invoke:
    mov qword ptr [rbx+0C0h],0
    lea r9,[rbx+0C0h]
    ; The local helper's return address requires a separate aligned shadow area.
    sub rsp,28h
    call qword ptr [rbx+30h]
    add rsp,28h
    ret
RestoreContext:
    mov rcx,qword ptr [rbx+60h]
    test rcx,rcx
    jz RestoreDone
    mov rdx,qword ptr [rbx+20h]
    mov rax,qword ptr [rbx+28h]
    cmp qword ptr [rdx+10h],rax
    jne RestoreDone
    lea r8,[rbx+118h]
    sub rsp,28h
    call Invoke
    add rsp,28h
RestoreDone:
    ret
Invalid:
    mov eax,-3
    jmp Done
Insufficient:
    mov eax,-10
    jmp Done
Unavailable:
    mov eax,-11
    jmp Done
PriceChanged:
    mov eax,-12
    jmp Done
NoAuthority:
    mov eax,-13
    jmp Done
Paying:
    mov eax,-14
    jmp Done
BeforeError:
    mov eax,-20
    jmp Done
ActionError:
    call RestoreContext
    mov eax,-21
    jmp Done
BillingError:
    mov eax,-22
    jmp Done
NotifyError:
    mov dword ptr [rbx+0CCh],-1 ; Final balance unavailable; never report a fabricated zero cost.
    mov eax,2 ; Action/billing completed; currency notification is unconfirmed.
Done:
    mov dword ptr [rbx+0D4h],eax
    add rsp,20h
    pop rbx
    ret
RemoteCommerce endp
end
