; One game-thread validation/restore commit. RCX is the owned capacity state.
.code
CapacityRestore proc
    push rbx
    push rsi
    push rdi
    sub rsp,40h
    mov rbx,rcx
    cmp byte ptr [rbx+90h],1
    ja Invalid
    xor eax,eax
    mov qword ptr [rsp],rax
    mov qword ptr [rsp+10h],rax
    mov rax,qword ptr [rbx+80h]
    test rax,rax
    jz Invalid
    mov rax,qword ptr [rax]
    cmp rax,qword ptr [rbx+88h]
    jne Invalid
    mov qword ptr [rsp+30h],rax
    mov rax,qword ptr [rbx+98h]
    test rax,rax
    jz Invalid
    movzx eax,byte ptr [rax]
    cmp eax,1
    ja Invalid
    mov byte ptr [rsp+38h],al
    xor esi,esi
    xor edi,edi
WalletLoop:
    mov rax,qword ptr [rsp+30h]
    mov rcx,qword ptr [rax+rsi*8+80h]
    test rcx,rcx
    jz NextWallet
    cmp qword ptr [rcx+10h],0
    je Invalid
    cmp byte ptr [rcx+220h],0
    je NextWallet
    mov r9d,dword ptr [rcx+2A4h]
    cmp r9d,1
    ja Invalid
    mov rdx,qword ptr [rcx+0F0h]
    test rdx,rdx
    jz Invalid
    cmp qword ptr [rdx+78h],rcx
    jne Invalid
    mov rax,qword ptr [rdx+10h]
    test rax,rax
    jz Invalid
    cmp rdx,qword ptr [rbx+r9*8]
    jne CaptureNew
    cmp rax,qword ptr [rbx+r9*8+10h]
    jne CaptureNew
    mov eax,dword ptr [rbx+r9*4+20h]
    test eax,eax
    jle Invalid
    cmp eax,1000000
    jg Invalid
    mov rcx,rsi
    shl rcx,4
    mov qword ptr [rsp+rcx],rdx
    mov dword ptr [rsp+rcx+8],eax
    mov al,byte ptr [rbx+r9+28h]
    jmp HaveOriginal
CaptureNew:
    cmp byte ptr [rbx+90h],1
    jne Invalid
    mov eax,dword ptr [rdx+54h]
    test eax,eax
    jle Invalid
    cmp eax,1000000
    jg Invalid
    mov rcx,rsi
    shl rcx,4
    mov qword ptr [rsp+rcx],rdx
    mov dword ptr [rsp+rcx+8],eax
    mov al,byte ptr [rdx+51h]
HaveOriginal:
    cmp al,1
    ja Invalid
    mov byte ptr [rsp+rcx+0Ch],al
    mov byte ptr [rsp+rcx+0Dh],r9b
IFDEF PHYSICAL_HANDOFF
    ; The optional two 24-byte records identify wallets and both capacities.
    lea r8,[rsi+rsi*2]
    lea r8,[rbx+r8*8+0A0h]
    cmp rdx,qword ptr [r8]
    jne Invalid
    mov rax,qword ptr [rdx+10h]
    cmp rax,qword ptr [r8+8]
    jne Invalid
    mov eax,dword ptr [r8+14h]
    cmp eax,35
    jbe Invalid
    cmp eax,120
    jbe HandoffFinite
    ; A hidden local P2 wallet keeps its own stock capacity when the
    ; solo player's physical bag changes mode.
    cmp esi,1
    jne Invalid
    cmp byte ptr [rsp+38h],0
    jne Invalid
    cmp eax,dword ptr [r8+10h]
    jne Invalid
HandoffFinite:
    mov word ptr [rsp+rcx+0Eh],ax
    cmp byte ptr [rbx+90h],1
    jne HandoffRestore
    cmp dword ptr [rdx+54h],eax
    jne Invalid
    mov eax,dword ptr [r8+10h]
    mov dword ptr [rsp+rcx+8],eax
    jmp HandoffReady
HandoffRestore:
    mov eax,dword ptr [rsp+rcx+8]
    cmp eax,dword ptr [r8+10h]
    jne Invalid
    cmp dword ptr [rdx+54h],7FFFFFFFh
    jne Invalid
HandoffReady:
ENDIF
    mov rax,qword ptr [rdx+60h]
    test rax,rax
    jz Invalid
    mov rax,qword ptr [rax+30h]
    test rax,rax
    jz Invalid
    mov edx,dword ptr [rax+20h]
    test edx,edx
    js Invalid
    cmp edx,128
    ja Invalid
    mov r9,qword ptr [rax+18h]
    test edx,edx
    jz SumReady
    test r9,r9
    jz Invalid
SumReady:
    xor r8d,r8d
    xor r10,r10
    xor r11,r11
EntryLoop:
    cmp r8d,edx
    jae CheckTotal
    mov rax,r8
    shl rax,4
    add rax,r9
    cmp dword ptr [rax+20h],0
    jl NextEntry
    mov ecx,dword ptr [rax+2Ch]
    test ecx,ecx
    js Invalid
    add r10,rcx
    cmp dword ptr [rax+28h],1
    ja NextEntry
    add r11,rcx
NextEntry:
    inc r8d
    jmp EntryLoop
CheckTotal:
    mov rax,rsi
    shl rax,4
    mov ecx,dword ptr [rsp+rax+8]
    cmp byte ptr [rbx+90h],1
    je TotalReady
IFDEF PHYSICAL_HANDOFF
    movzx ecx,word ptr [rsp+rax+0Eh]
    cmp r10,rcx
    ja TooMany
    cmp ecx,120
    ja TotalReady
    ; A calibrated physical purse only handles coins and gems.
    cmp r10,r11
    jne Invalid
    jmp TotalReady
ENDIF
    cmp r10,rcx
    ja TooMany
    ; A local PlayerTwo object also exists in solo play; its hidden purse is
    ; restored, but must not force the active ruler to bank PlayerTwo's coins.
    cmp esi,1
    jne PhysicalBudget
    cmp byte ptr [rsp+38h],0
    jne PhysicalBudget
    mov rax,qword ptr [rsp+30h]
    mov rax,qword ptr [rax+80h]
    test rax,rax
    jz PhysicalBudget
    cmp byte ptr [rax+220h],0
    jne TotalReady
PhysicalBudget:
    cmp r11,35
    ja TooMany
TotalReady:
    inc edi
NextWallet:
    inc esi
    cmp esi,2
    jb WalletLoop
    test edi,edi
    jz Invalid
IFDEF PHYSICAL_HANDOFF
    cmp edi,dword ptr [rbx+0D0h]
    jne Invalid
ENDIF
    cmp byte ptr [rbx+90h],1
    je BeginCommit
    mov byte ptr [rbx+30h],0
BeginCommit:
    xor esi,esi
Commit:
    mov rdx,rsi
    shl rdx,4
    mov rcx,qword ptr [rsp+rdx]
    test rcx,rcx
    jz CommitNext
    mov eax,dword ptr [rsp+rdx+8]
    cmp byte ptr [rbx+90h],1
    jne RestoreFields
    movzx r8d,byte ptr [rsp+rdx+0Dh]
    mov dword ptr [rbx+r8*4+20h],eax
    mov al,byte ptr [rsp+rdx+0Ch]
    mov byte ptr [rbx+r8+28h],al
    mov rax,qword ptr [rcx+10h]
    mov qword ptr [rbx+r8*8+10h],rax
    mov qword ptr [rbx+r8*8],rcx
    mov dword ptr [rcx+54h],7FFFFFFFh
    mov byte ptr [rcx+51h],0
    cmp dword ptr [rcx+54h],7FFFFFFFh
    jne Rollback
    cmp byte ptr [rcx+51h],0
    jne Rollback
    jmp CommitNext
RestoreFields:
IFDEF PHYSICAL_HANDOFF
    movzx eax,word ptr [rsp+rdx+0Eh]
ENDIF
    mov dword ptr [rcx+54h],eax
    cmp dword ptr [rcx+54h],eax
    jne Rollback
    mov al,byte ptr [rsp+rdx+0Ch]
    mov byte ptr [rcx+51h],al
    cmp byte ptr [rcx+51h],al
    jne Rollback
CommitNext:
    inc esi
    cmp esi,2
    jb Commit
    mov al,byte ptr [rbx+90h]
    mov byte ptr [rbx+30h],al
    mov eax,1
    jmp Finish
Rollback:
    xor esi,esi
RollbackLoop:
    mov rdx,rsi
    shl rdx,4
    mov rcx,qword ptr [rsp+rdx]
    test rcx,rcx
    jz RollbackNext
IFDEF PHYSICAL_HANDOFF
    cmp byte ptr [rbx+90h],1
    jne RollbackInfinite
    movzx eax,word ptr [rsp+rdx+0Eh]
    mov dword ptr [rcx+54h],eax
    mov al,byte ptr [rsp+rdx+0Ch]
    mov byte ptr [rcx+51h],al
    jmp RollbackNext
RollbackInfinite:
ENDIF
    mov dword ptr [rcx+54h],7FFFFFFFh
    mov byte ptr [rcx+51h],0
RollbackNext:
    inc esi
    cmp esi,2
    jb RollbackLoop
IFDEF PHYSICAL_HANDOFF
    mov al,byte ptr [rbx+90h]
    xor al,1
    mov byte ptr [rbx+30h],al
ELSE
    mov byte ptr [rbx+30h],1
ENDIF
    mov eax,-6
    jmp Finish
TooMany:
    mov eax,-4
    jmp Finish
Invalid:
    mov eax,-3
Finish:
    add rsp,40h
    pop rdi
    pop rsi
    pop rbx
    ret
CapacityRestore endp
end
