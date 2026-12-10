; Position-independent Unity main-thread bridge. Data layout matches trainer_core.cpp.
; Assemble with ml64; build_native.py extracts .text without linking or relocations.
.code
BridgeBase label byte
    db 80h dup(0)
MainThreadStub proc
    cmp dword ptr [BridgeBase+04h], 0
    je Original
    cmp dword ptr [BridgeBase+14h], 0
    jne Original
    push rax
    push rbx
    push rcx
    push rdx
    push rsi
    push rdi
    push rbp
    push r8
    push r9
    push r10
    push r11
    push r12
    push r13
    push r14
    push r15
    sub rsp, 30h
    ; Only the camera associated with this request may execute its payload.
    cmp rcx, qword ptr [BridgeBase+1828h]
    jne Restore
    mov eax, 1
    xchg eax, dword ptr [BridgeBase+14h]
    test eax, eax
    jne Restore
    mov rax, qword ptr [BridgeBase+1800h]
    test rax, rax
    jz SceneChanged
    mov rbx, qword ptr [BridgeBase+1808h]
    cmp qword ptr [rax+58h], rbx
    jne SceneChanged
    mov rdx, qword ptr [BridgeBase+1810h]
    cmp qword ptr [rax+80h], rdx
    jne SceneChanged
    cmp qword ptr [rdx+98h], rcx
    jne SceneChanged
    mov rax, qword ptr [BridgeBase+1830h]
    cmp qword ptr [rcx+10h], rax
    jne SceneChanged
    mov rax, qword ptr [BridgeBase+1818h]
    cmp qword ptr [rbx+80h], rax
    jne SceneChanged
    mov rdx, qword ptr [BridgeBase+1820h]
    cmp qword ptr [rax+10h], rdx
    jne SceneChanged
    cmp dword ptr [BridgeBase+04h], 5
    je TeleportCommand
    cmp dword ptr [BridgeBase+04h], 7
    je TreasuryCommand
    cmp dword ptr [BridgeBase+04h], 6
    je LandmarkCommand
    cmp dword ptr [BridgeBase+04h], 4
    jne NeedDebugTools
    cmp dword ptr [BridgeBase+58h], 0
    je NeedDebugTools
    cmp dword ptr [BridgeBase+58h], 3
    jne ExecMethod
NeedDebugTools:
    mov rax, qword ptr [BridgeBase+40h]
    test rax, rax
    jz NoInstance
    mov rbx, qword ptr [rax]
    test rbx, rbx
    jz NoInstance
    cmp qword ptr [rbx+10h], 0
    je NoInstance
    mov qword ptr [BridgeBase+18h], rbx
    mov rcx, rbx
    xor edx, edx
    call qword ptr [BridgeBase+20h]
    test rax, rax
    jz CheckCommand
    mov rcx, rax
    mov edx, 1
    xor r8d, r8d
    call qword ptr [BridgeBase+28h]
CheckCommand:
    mov eax, dword ptr [BridgeBase+04h]
    cmp eax, 4
    je ExecMethod
    cmp eax, 1
    je OpenMenu
    cmp eax, 2
    je CloseMenu
    cmp dword ptr [rbx+52Ch], 3
    je CloseMenu
OpenMenu:
    mov edx, 3
    jmp ApplyState
CloseMenu:
    mov edx, 1
ApplyState:
    mov rcx, rbx
    xor r8d, r8d
    call qword ptr [BridgeBase+30h]
    mov eax, dword ptr [rbx+52Ch]
    mov dword ptr [BridgeBase+0Ch], eax
    mov eax, 1
    jmp PublishResult
ExecMethod:
    mov rax, qword ptr [BridgeBase+48h]
    test rax, rax
    jz BadFunction
    mov edx, dword ptr [BridgeBase+58h]
    cmp edx, 1
    je OneArgument
    cmp edx, 2
    je TwoArguments
    cmp edx, 3
    je InstanceFloat
    cmp edx, 4
    je StaticFloat
    cmp edx, 5
    je ThreeArguments
    cmp edx, 6
    je FourArguments
    mov rcx, rbx
    mov rdx, qword ptr [BridgeBase+50h]
    jmp InvokeMethod
OneArgument:
    mov rcx, qword ptr [BridgeBase+50h]
    xor edx, edx
    jmp InvokeMethod
TwoArguments:
    mov rcx, qword ptr [BridgeBase+50h]
    mov rdx, qword ptr [BridgeBase+60h]
    jmp InvokeMethod
ThreeArguments:
    mov rcx, qword ptr [BridgeBase+50h]
    mov rdx, qword ptr [BridgeBase+60h]
    mov r8, qword ptr [BridgeBase+70h]
    xor r9d, r9d
    call rax
    jmp MethodResult
FourArguments:
    mov rcx, qword ptr [BridgeBase+50h]
    mov rdx, qword ptr [BridgeBase+60h]
    mov r8, qword ptr [BridgeBase+70h]
    mov r9, qword ptr [BridgeBase+78h]
    call rax
    jmp MethodResult
InstanceFloat:
    mov rcx, rbx
    movss xmm1, dword ptr [BridgeBase+50h]
    xor edx, edx
    jmp FloatInvoke
StaticFloat:
    xor ecx, ecx
    xor edx, edx
    movss xmm0, dword ptr [BridgeBase+50h]
FloatInvoke:
    xor r8d, r8d
    xor r9d, r9d
    call rax
    jmp MethodResult
InvokeMethod:
    xor r8d, r8d
    xor r9d, r9d
    call rax
MethodResult:
    mov qword ptr [BridgeBase+68h], rax
    movss dword ptr [BridgeBase+78h], xmm0
    mov eax, 1
    jmp PublishResult
TeleportCommand:
    call TeleportMonarch
    jmp PublishResult
TreasuryCommand:
    call TransferTreasury
    jmp PublishResult
LandmarkCommand:
    call ResolveLandmark
    jmp PublishResult
SceneChanged:
    mov eax, -3
    jmp PublishResult
BadFunction:
    mov eax, -2
    jmp PublishResult
NoInstance:
    mov eax, -1
PublishResult:
    mov dword ptr [BridgeBase+08h], eax
    mov dword ptr [BridgeBase+04h], 0
    mov dword ptr [BridgeBase+14h], 0
Restore:
    add rsp, 30h
    pop r15
    pop r14
    pop r13
    pop r12
    pop r11
    pop r10
    pop r9
    pop r8
    pop rbp
    pop rdi
    pop rsi
    pop rdx
    pop rcx
    pop rbx
    pop rax
Original:
    ; 24-byte displaced-prologue replay slot. Default holds the 16-byte 2.4.7/2.5.0
    ; MainCamera.LateUpdate prologue + 8 NOPs; layout 3 (2.5.1) writes its 19-byte
    ; prologue + 5 NOPs here before publishing the entry hook.
    db 40h,55h,53h,57h,48h,8Dh,6Ch,24h,0B9h,48h,81h,0ECh,0F0h,00h,00h,00h
    db 90h,90h,90h,90h,90h,90h,90h,90h
    jmp qword ptr [BridgeBase+38h]
MainThreadStub endp

; Query the game's own Nullable<float> resolver; only move when HasValue is true.
ResolveLandmark proc
    push rbx
    sub rsp, 20h
    lea rbx, TeleportRequest
    mov rax, qword ptr [rbx+50h]
    mov rcx, qword ptr [rbx]
    cmp qword ptr [rax+80h], rcx
    jne LandmarkSceneChanged
    mov rcx, qword ptr [rbx+58h]
    mov edx, dword ptr [rbx+68h]
    xor r8d, r8d
    call qword ptr [rbx+60h]
    mov qword ptr [BridgeBase+68h], rax
    test al, al
    jz LandmarkMissing
    shr rax, 20h
    mov ecx, eax
    and ecx, 7F800000h
    cmp ecx, 7F800000h
    je LandmarkMissing
    mov dword ptr [rbx+48h], eax
    cmp dword ptr [rbx+6Ch], 0
    jne LandmarkQueryOnly
    call TeleportMonarch
    jmp LandmarkReturn
LandmarkQueryOnly:
    mov eax, 1
    jmp LandmarkReturn
LandmarkMissing:
    mov eax, -4
    jmp LandmarkReturn
LandmarkSceneChanged:
    mov eax, -3
LandmarkReturn:
    add rsp, 20h
    pop rbx
    ret
ResolveLandmark endp

; Command 5 is one indivisible main-thread operation. No LateUpdate between steps.
TeleportMonarch proc
    push rbx
    push rsi
    push rdi
    push r12
    push r13
    push r14
    sub rsp, 0A8h
    lea rbx, TeleportRequest
    mov rcx, qword ptr [rbx]
    mov rax, qword ptr [rbx+50h]
    cmp qword ptr [rax+80h], rcx
    jne TeleportFailed
    cmp qword ptr [rcx+10h], 0
    je TeleportFailed
    xor edx, edx
    call qword ptr [rbx+18h]
    test rax, rax
    jz TeleportFailed
    mov r12, rax
    xor r13d, r13d
    mov rcx, qword ptr [rbx]
    mov rax, qword ptr [rbx+08h]
    cmp qword ptr [rcx+1B8h], rax
    jne TeleportFailed
    mov rcx, rax
    test rcx, rcx
    jz MountReady
    cmp qword ptr [rcx+10h], 0
    je TeleportFailed
    xor edx, edx
    call qword ptr [rbx+18h]
    test rax, rax
    jz TeleportFailed
    mov r13, rax
MountReady:
    mov rcx, qword ptr [rbx+10h]
    cmp qword ptr [rcx+10h], 0
    je TeleportFailed
    xor edx, edx
    call qword ptr [rbx+18h]
    test rax, rax
    jz TeleportFailed
    mov r14, rax
    mov rcx, qword ptr [rbx]
    xor edx, edx
    call qword ptr [rbx+30h]
    test rax, rax
    jz TeleportFailed
    mov rsi, rax
    ; Transform.get_position returns Vector3 via RCX's result buffer (not RAX alone).
    lea rcx, [rsp+30h]
    mov rdx, r12
    xor r8d, r8d
    call qword ptr [rbx+20h]
    mov eax, dword ptr [rbx+48h]
    mov dword ptr [rsp+30h], eax
    mov eax, dword ptr [rbx+4Ch]
    test eax, 7FFFFFFFh
    jz PreservePlayerY
    mov dword ptr [rsp+34h], eax
PreservePlayerY:
    lea rcx, [rsp+40h]
    mov rdx, r14
    xor r8d, r8d
    call qword ptr [rbx+20h]
    mov eax, dword ptr [rbx+48h]
    mov dword ptr [rsp+40h], eax
MovePlayer:
    ; Move the parent first; moving a mounted child first would offset it again.
    mov rcx, r12
    lea rdx, [rsp+30h]
    xor r8d, r8d
    call qword ptr [rbx+28h]
    test r13, r13
    jz SyncCamera
    mov rcx, r13
    lea rdx, [rsp+30h]
    xor r8d, r8d
    call qword ptr [rbx+28h]
SyncCamera:
    ; Cosmetic TeleportFlash dereferences two optional sprite effects and can
    ; throw during mount changes. Movement must not depend on those effects.
    mov rdi, qword ptr [rbx+10h]
    mov byte ptr [rsp+50h], 1
    ; runtime_invoke takes reference arguments directly; value arguments by address.
    mov qword ptr [rsp+60h], rsi
    lea rax, [rsp+50h]
    mov qword ptr [rsp+68h], rax
    mov qword ptr [rsp+70h], rax
    mov qword ptr [rsp+78h], rax
    mov qword ptr [rsp+80h], 0
    mov rcx, qword ptr [rbx+38h]
    mov rdx, rdi
    lea r8, [rsp+60h]
    lea r9, [rsp+80h]
    call qword ptr [rbx+40h]
    cmp qword ptr [rsp+80h], 0
    jne CameraInvokeFailed
    mov eax, dword ptr [rbx+48h]
    mov dword ptr [rdi+74h], eax
    mov dword ptr [rdi+0ECh], eax
    ; _velocity is a Vector3 at +B8h. +24h is NOT velocity, +20h is lead.
    mov qword ptr [rdi+0C8h], 0
    mov dword ptr [rdi+0D0h], 0
    mov rcx, r14
    lea rdx, [rsp+40h]
    xor r8d, r8d
    call qword ptr [rbx+28h]
    mov eax, 1
    jmp TeleportReturn
CameraInvokeFailed:
    mov eax, -6
    jmp TeleportReturn
TeleportFailed:
    mov eax, -3
TeleportReturn:
    add rsp, 0A8h
    pop r14
    pop r13
    pop r12
    pop rdi
    pop rsi
    pop rbx
    ret
TeleportMonarch endp
    ; Fixed payload offset; compiler and generator enforce that code fits before it.
    ORG 800h
TeleportRequest label byte
    db 70h dup(0)
    ORG 900h
; Single main-thread transaction. No native calls, allocations or callbacks.
; 1000: bank/native, wallet/native, map/entries, entry, owner/native,
; 1048: mode (0 deposit, 1 refill, 2 capacity exit, 3 exit-credit return), target.
; 1050: maximum mode-3 withdrawal. Read atomically with the current balance.
TransferTreasury proc
    lea r10, [BridgeBase+1000h]
    mov r11, qword ptr [r10]
    mov rax, qword ptr [r10+8]
    cmp qword ptr [r11+10h], rax
    jne TreasuryInvalid
    mov rax, qword ptr [BridgeBase+1808h]
    mov rax, qword ptr [rax+1C0h]
    test rax, rax
    jz TreasuryBankReady
    cmp rax, r11
    jne TreasuryInvalid
TreasuryBankReady:
    mov rcx, qword ptr [r10+10h]
    mov rax, qword ptr [r10+18h]
    cmp qword ptr [rcx+10h], rax
    jne TreasuryInvalid
    mov rax, qword ptr [rcx+60h]
    test rax, rax
    jz TreasuryInvalid
    mov rax, qword ptr [rax+30h]
    cmp rax, qword ptr [r10+20h]
    jne TreasuryInvalid
    mov rdx, qword ptr [rax+18h]
    cmp rdx, qword ptr [r10+28h]
    jne TreasuryInvalid
    mov r8, qword ptr [r10+30h]
    cmp dword ptr [r8], 0
    jl TreasuryInvalid
    cmp dword ptr [r8+8], 0
    jne TreasuryInvalid
    mov rdx, qword ptr [r10+38h]
    mov rax, qword ptr [r10+40h]
    cmp qword ptr [rdx+10h], rax
    jne TreasuryInvalid
    mov eax, dword ptr [r8+0Ch]
    test eax, eax
    js TreasuryInvalid
    cmp eax, 99999999
    jg TreasuryInvalid
    mov r9d, dword ptr [r11+0B0h]
    test r9d, r9d
    js TreasuryInvalid
    cmp r9d, 99999999
    jg TreasuryInvalid
    cmp dword ptr [r10+48h], 1
    je TreasuryWithdraw
    cmp dword ptr [r10+48h], 3
    je TreasuryWithdraw
    cmp dword ptr [r10+48h], 2
    je TreasuryDepositPlayer
    cmp qword ptr [rdx+98h], rcx
    jne TreasuryInvalid
    cmp byte ptr [rdx+40h], 0
    jne TreasuryInvalid
    jmp TreasuryDeposit
TreasuryDepositPlayer:
    cmp rdx, qword ptr [BridgeBase+1818h]
    jne TreasuryInvalid
    cmp qword ptr [rdx+0F0h], rcx
    jne TreasuryInvalid
TreasuryDeposit:
    sub eax, dword ptr [r10+4Ch]
    jle TreasuryNoop
    add r9d, eax
    cmp r9d, 99999999
    jg TreasuryNoop
    mov edx, dword ptr [r10+4Ch]
    mov dword ptr [r8+0Ch], edx
    mov dword ptr [r11+0B0h], r9d
    jmp TreasuryDone
TreasuryWithdraw:
    mov rax, qword ptr [BridgeBase+1818h]
    cmp rdx, rax
    jne TreasuryInvalid
    cmp qword ptr [rdx+0F0h], rcx
    jne TreasuryInvalid
    mov edx, dword ptr [r10+4Ch]
    sub edx, dword ptr [r8+0Ch]
    jle TreasuryNoop
    cmp edx, r9d
    cmovg edx, r9d
    cmp dword ptr [r10+48h], 3
    jne TreasuryWithdrawCommit
    cmp edx, dword ptr [BridgeBase+1050h]
    cmovg edx, dword ptr [BridgeBase+1050h]
TreasuryWithdrawCommit:
    add dword ptr [r8+0Ch], edx
    sub dword ptr [r11+0B0h], edx
    mov eax, edx
    jmp TreasuryDone
TreasuryNoop:
    xor eax, eax
TreasuryDone:
    mov qword ptr [BridgeBase+68h], rax
    mov eax, 1
    ret
TreasuryInvalid:
    mov eax, -3
    ret
TransferTreasury endp
    ORG 1000h
    db 0
end
