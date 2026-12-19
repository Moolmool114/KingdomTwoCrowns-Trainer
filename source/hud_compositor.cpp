#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <dcomp.h>
#include <wrl/client.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstddef>
#include <memory>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <vector>
#include "hud_transform_reader.h"

using Microsoft::WRL::ComPtr;
constexpr size_t CpuLimit = 32 * 1024 * 1024;
constexpr size_t TileLimit = 256;
constexpr UINT TileSide = 512;
constexpr int WarningWave = 3;
constexpr int MapLocator = 4;
constexpr int MapLocatorLock = 5;
constexpr size_t LocatorTileLimit = 4;
constexpr double WarningSeconds = 1.50;
constexpr double LocatorSeconds = 1.20;
constexpr double LocatorLifetime = 8.;
constexpr wchar_t WindowClass[] = L"CrownwatchHudCompositionR124";

struct View {
    uint64_t camera, native;
    int x, y, w, h;
    double left, span, terrain;
};
struct Scene {
    uint64_t epoch, revision;
    int x, y, w, h, rate, viewCount;
    double offsetSeconds;
    View views[2];
};
struct TileSource {
    uint64_t key;
    int view, x, y, w, h, moving;
    double clampLow, clampHigh, worldAnchor;
    const uint32_t* pixels;
    uintptr_t actor, actorNative;
    double actorX;
};
struct Trace {
    uint64_t sequence, revision;
    int64_t tick, sample, expected;
    double left, span;
};
struct State {
    uint64_t revision, commits, longGaps, bytes;
    int32_t result, visible, running;
    uint32_t locatorStarts, locatorWaves;
    uint64_t mapRevision, mapCommits;
};

static int64_t Qpc() { LARGE_INTEGER value{}; QueryPerformanceCounter(&value); return value.QuadPart; }

struct Tile {
    TileSource shape{};
    std::vector<uint32_t> bytes;
};
struct Frame {
    Scene scene{};
    std::vector<Tile> tiles;
    size_t bytes = 0;
};
struct Sample {
    int64_t stamp = 0;
    std::array<double, 2> left{}, span{}, terrain{};
};
struct Texture {
    uint64_t key;
    int w, h;
    ComPtr<IDCompositionSurface> surface;
};
struct ActorPose {
    int64_t stamp = 0;
    double x = 0.;
};
struct Actor {
    uintptr_t managed = 0, native = 0;
    ActorPose current{}, previous{};
};
struct Sprite {
    TileSource shape{};
    std::shared_ptr<Texture> texture;
    ComPtr<IDCompositionVisual2> visual;
    int offset = 0;
    int vertical = 0;
    size_t actorIndex = 0;
    bool visible = true;
};
struct VisualFrame {
    Scene scene{};
    ComPtr<IDCompositionVisual2> root;
    std::array<ComPtr<IDCompositionVisual2>,2> views;
    std::array<ComPtr<IDCompositionTranslateTransform>,2> movement;
    std::array<int,2> offsets{};
    std::array<int,2> vertical{};
    std::array<bool,2> drawable{true,true};
    std::vector<Sprite> sprites;
    std::vector<Actor> actors;
    std::unordered_map<uintptr_t,size_t> actorIndices;
    std::unordered_map<uint64_t,std::shared_ptr<Texture>> textures;
    size_t nextTile = 0;
    size_t bytes = 0;
    uint32_t locatorStarts = 0, locatorWaves = 0;
};

static LRESULT CALLBACK HudWndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_NCHITTEST) return HTTRANSPARENT;
    if (msg == WM_MOUSEACTIVATE) return MA_NOACTIVATE;
    if (msg == WM_ERASEBKGND) return 1;
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static BOOL StackOverGame(HWND hud, HWND game) {
    constexpr UINT flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER;
    if (!game) return SetWindowPos(hud,HWND_TOPMOST,0,0,0,0,flags);
    const auto topmost = [](HWND w) { return (GetWindowLongPtrW(w,GWL_EXSTYLE)&WS_EX_TOPMOST)!=0; };
    const bool gameTop = topmost(game);
    if (topmost(hud)!=gameTop &&
        !SetWindowPos(hud,gameTop?HWND_TOPMOST:HWND_NOTOPMOST,0,0,0,0,flags)) return FALSE;
    HWND previous=GetWindow(game,GW_HWNDPREV);
    if (previous==hud) return TRUE;
    if (!previous || topmost(previous)!=gameTop) previous=gameTop?HWND_TOPMOST:HWND_TOP;
    return SetWindowPos(hud,previous,0,0,0,0,flags);
}

struct LocatorClock {
    double event = 0.;
    int64_t started = 0;
};

struct Presenter {
    HWND game = nullptr, hwnd = nullptr;
    HANDLE process = nullptr, wake = nullptr, timer = nullptr;
    DWORD gamePid = 0;
    bool diagnostic = false;
    const int64_t frequency;
    const int64_t origin = Qpc();
    std::mutex lock, traceLock;
    std::thread worker;
    std::atomic<bool> stopped{false};
    std::atomic<HWND> auxiliary{nullptr};
    std::atomic<bool> surfaceActive{true};
    std::atomic<uint64_t> epoch{0}, revision{0}, commits{0}, longGaps{0}, bytes{0};
    std::atomic<int32_t> result{S_OK}, visible{0}, running{0};
    std::atomic<uint32_t> locatorStarts{0}, locatorWaves{0};
    std::shared_ptr<Frame> pending, pendingMap;
    std::atomic<uint64_t> mapRevision{0}, mapCommits{0};
    ComPtr<ID3D11Device> gpu;
    ComPtr<ID3D11DeviceContext> context;
    ComPtr<IDCompositionDesktopDevice> comp;
    ComPtr<IDCompositionTarget> target;
    ComPtr<IDCompositionVisual2> root;
    std::unique_ptr<VisualFrame> front, back, mapFront;
    std::shared_ptr<Frame> uploading;
    ComPtr<IDCompositionSurface> tagPixels;
    ComPtr<IDCompositionVisual2> tagVisual;
    std::array<Sample,64> history{};
    size_t next = 0, count = 0;
    size_t nextActor = 0;
    int64_t lastCommit = 0, lastWindowCheck = 0;
    int64_t nextMotion = 0;
    Sample previousSelection{};
    uint64_t historyEpoch = 0;
    bool gameVisible = false;
    uint64_t locatorEpoch = 0;
    std::array<LocatorClock,2> locatorClocks{};
    std::array<Trace,4096> trace{};
    size_t traceWrite = 0, traceCount = 0;

    Presenter() : frequency([] { LARGE_INTEGER f{}; QueryPerformanceFrequency(&f); return f.QuadPart; }()) {}

    ~Presenter() {
        stopped = true;
        if (wake) SetEvent(wake);
        if (worker.joinable()) worker.join();
        if (timer) CloseHandle(timer);
        if (wake) CloseHandle(wake);
        if (process) CloseHandle(process);
    }

    HRESULT initialize() {
        if (!SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2))
            SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE);
        auto instance = GetModuleHandleW(nullptr);
        WNDCLASSW wc{};
        wc.lpfnWndProc = HudWndProc;
        wc.hInstance = instance;
        wc.lpszClassName = WindowClass;
        if (!RegisterClassW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS)
            return HRESULT_FROM_WIN32(GetLastError());
        hwnd = CreateWindowExW(WS_EX_NOREDIRECTIONBITMAP | WS_EX_NOACTIVATE |
                              WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW,
                              WindowClass, L"", WS_POPUP | WS_DISABLED,
                              0, 0, 1, 1, nullptr, nullptr, instance, nullptr);
        if (!hwnd) return HRESULT_FROM_WIN32(GetLastError());
        // Layering makes WS_EX_TRANSPARENT apply to cross-thread hit testing.
        // No redirection bitmap is required for the DirectComposition visuals.
        if (!SetLayeredWindowAttributes(hwnd,0,255,LWA_ALPHA))
            return HRESULT_FROM_WIN32(GetLastError());
        HRESULT hr = D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr,
                    D3D11_CREATE_DEVICE_BGRA_SUPPORT, nullptr, 0, D3D11_SDK_VERSION, &gpu, nullptr, &context);
        if (FAILED(hr)) return hr;
        ComPtr<IDXGIDevice> dxgi;
        if (FAILED(hr=gpu.As(&dxgi))) return hr;
        if (FAILED(hr=DCompositionCreateDevice2(dxgi.Get(), IID_PPV_ARGS(&comp)))) return hr;
        if (FAILED(hr=comp->CreateTargetForHwnd(hwnd, TRUE, &target))) return hr;
        if (FAILED(hr=comp->CreateVisual(&root))) return hr;
        return target->SetRoot(root.Get());
    }

    void hide() {
        if (visible.exchange(0)) ShowWindow(hwnd, SW_HIDE);
        lastCommit = 0;
    }

    bool matchingWindow(const Scene& s, int64_t now) {
        if (!surfaceActive.load()) return false;
        if (!game) return true;
        if (now-lastWindowCheck < frequency/60) return gameVisible;
        lastWindowCheck = now;
        POINT pt{};
        RECT r{};
        DWORD pid = 0;
        GetWindowThreadProcessId(game, &pid);
        if (pid != gamePid || IsIconic(game) || !GetClientRect(game,&r) || !ClientToScreen(game,&pt) ||
            pt.x!=s.x || pt.y!=s.y || r.right!=s.w || r.bottom!=s.h) return gameVisible = false;
        const HWND fg = GetForegroundWindow();
        if (!fg || fg == game || fg == auxiliary.load()) return gameVisible = true;
        // A click on a HUD control can activate an owned window before the
        // Tk thread publishes its HWND. Keep the same game's HUD in that gap.
        DWORD foregroundPid=0;
        GetWindowThreadProcessId(fg,&foregroundPid);
        return gameVisible = foregroundPid==GetCurrentProcessId();
    }

    bool camera(const Scene& scene, Sample& out) {
        if (!process) {
            const double elapsed = double(Qpc()-origin)/frequency;
            for (int i=0; i<scene.viewCount; ++i) {
                const View& v = scene.views[i];
                out.left[i] = v.left + std::sin(elapsed*2.7+i)*v.span*.08;
                out.span[i] = v.span;
                out.terrain[i] = v.terrain;
            }
            out.stamp = Qpc();
            return true;
        }
        auto read = [&](uintptr_t address, void* data, size_t n) {
            SIZE_T copied = 0;
            return HudUserPointer(address) && n <= 160 &&
                ReadProcessMemory(process, reinterpret_cast<const void*>(address), data, n, &copied) && copied==n;
        };
        for (int i=0; i<scene.viewCount; ++i) {
            const View& v = scene.views[i];
            if (!v.camera) continue; // fixed-only viewport
            uintptr_t native = 0;
            double xyz[3]{};
            std::array<float,39> layout{};
            if (!read(v.camera+0x10,&native,sizeof(native)) || native!=v.native ||
                !HudReadTransform(read,v.camera,xyz) || !std::isfinite(xyz[0]) ||
                !read(native+0x448,layout.data(),sizeof(layout))) return false;
            const double y=layout[0], s=layout[2], a=layout[38], span=2*s*a;
            if (!(std::isfinite(y) && s>0 && s<1000 && a>0 && a<10 && span>1 && span<2000))
                return false;
            out.left[i] = xyz[0]-span*.5;
            out.span[i] = span;
            out.terrain[i] = .5+y/(scene.viewCount==2 ? s : 2*s);
        }
        out.stamp = Qpc();
        return true;
    }

    Sample cameraFor(const Scene& scene, int64_t& expected) {
        if (historyEpoch != scene.epoch) {
            historyEpoch = scene.epoch;
            count = next = 0;
            lastCommit = 0;
            nextMotion = 0;
            previousSelection={};
        }
        Sample fresh{};
        if (camera(scene,fresh)) {
            history[next] = fresh;
            next = (next+1)%history.size();
            count = std::min(history.size(),count+1);
        }
        if (!count) return {};
        const auto& latest = history[(next+history.size()-1)%history.size()];
        const auto now = Qpc();
        if (now-latest.stamp > frequency*12/100) return {};
        DCOMPOSITION_FRAME_STATISTICS stats{};
        auto period = frequency/scene.rate;
        if ((scene.offsetSeconds>0 || diagnostic) && SUCCEEDED(comp->GetFrameStatistics(&stats)) &&
            stats.timeFrequency.QuadPart==frequency && stats.nextEstimatedFrameTime.QuadPart>0) {
            auto estimated = stats.nextEstimatedFrameTime.QuadPart;
            const auto rate=stats.currentCompositionRate;
            // A stale DWM estimate can only be advanced one period, and
            // only if the composition and monitor rates agree.
            if (estimated<now && estimated>=now-period && rate.Denominator &&
                std::abs(double(rate.Numerator)/rate.Denominator-scene.rate)<1.) estimated+=period;
            if (estimated>=now && estimated<=now+2*period) expected=estimated;
        }
        if (!fresh.stamp || !expected || scene.offsetSeconds<=0) return latest;
        const int64_t wanted = expected-int64_t(scene.offsetSeconds*frequency);
        const Sample* best = &latest;
        int64_t error = std::abs(best->stamp-wanted);
        for (size_t age=1; age<count; ++age) {
            const auto& old = history[(next+history.size()-1-age)%history.size()];
            if (now-old.stamp > 3*period) break;
            const auto distance = std::abs(old.stamp-wanted);
            if (distance < error) { best=&old; error=distance; }
            if (old.stamp < wanted) break;
        }
        const auto selected=error<=period ? *best : latest;
        if (previousSelection.stamp>selected.stamp &&
            previousSelection.stamp>=now-2*period) return previousSelection;
        return selected;
    }

    HRESULT createBack(VisualFrame& targetFrame, const Frame& source) {
        const auto& scene=source.scene;
        targetFrame.scene=scene;
        HRESULT hr=comp->CreateVisual(&targetFrame.root);
        if (FAILED(hr)) return hr;
        for (int i=0; i<scene.viewCount; ++i) {
            const auto& v=scene.views[i];
            auto& visual=targetFrame.views[i];
            if (FAILED(hr=comp->CreateVisual(&visual)) ||
                FAILED(hr=visual->SetOffsetX(float(v.x))) ||
                FAILED(hr=visual->SetOffsetY(float(v.y))) ||
                FAILED(hr=visual->SetClip(D2D_RECT_F{0,0,float(v.w),float(v.h)})) ||
                FAILED(hr=targetFrame.root->AddVisual(visual.Get(), TRUE, nullptr)) ||
                FAILED(hr=comp->CreateTranslateTransform(&targetFrame.movement[i]))) return hr;
        }
        targetFrame.sprites.reserve(source.tiles.size());
        targetFrame.textures.reserve(source.tiles.size());
        return S_OK;
    }

    HRESULT paintPixels(IDCompositionSurface* pixels, UINT w, UINT h, const uint32_t* data) {
        ComPtr<IDXGISurface> surface;
        POINT point{};
        HRESULT hr=pixels->BeginDraw(nullptr,IID_PPV_ARGS(&surface),&point);
        if (FAILED(hr)) return hr;
        ComPtr<ID3D11Texture2D> output;
        hr=surface.As(&output);
        if (SUCCEEDED(hr)) {
            auto x=UINT(point.x), y=UINT(point.y);
            const D3D11_BOX rect{x,y,0,x+w,y+h,1};
            context->UpdateSubresource(output.Get(),0,&rect,data,w*4,0);
        }
        const HRESULT ended=pixels->EndDraw();
        return FAILED(hr) ? hr : ended;
    }

    HRESULT paintTag(uint64_t seq, bool scenePublished) {
        constexpr UINT w=78, h=4;
        HRESULT hr;
        if (!tagVisual) {
            if (FAILED(hr=comp->CreateSurface(w,h,DXGI_FORMAT_B8G8R8A8_UNORM,
                           DXGI_ALPHA_MODE_PREMULTIPLIED,&tagPixels)) ||
                FAILED(hr=comp->CreateVisual(&tagVisual)) ||
                FAILED(hr=tagVisual->SetContent(tagPixels.Get())) ||
                FAILED(hr=root->AddVisual(tagVisual.Get(),TRUE,nullptr))) return hr;
        }
        if (scenePublished && (FAILED(hr=tagVisual->SetOffsetX(float(front->scene.w/2-w/2))) ||
            FAILED(hr=tagVisual->SetOffsetY(float(std::nearbyint(front->scene.h*.623)))))) return hr;
        std::array<uint32_t,w*h> pixels{};
        constexpr bool guard[]={true,false,true,true};
        for (UINT col=0; col<26; ++col) {
            const bool bit=col<4 ? guard[col] : col>=22 ? guard[25-col] : ((seq>>(col-4))&1)!=0;
            for (UINT row=0; row<h; ++row)
                for (UINT pixel=0; pixel<3; ++pixel)
                    pixels[row*w+col*3+pixel]=bit?0xff01e6ff:0xffffd800;
        }
        return paintPixels(tagPixels.Get(),w,h,pixels.data());
    }

    HRESULT locatorEffect(IDCompositionVisual2* visual, const TileSource& d, int64_t started, bool fresh=false) {
        ComPtr<IDCompositionScaleTransform> scale;
        ComPtr<IDCompositionAnimation> extent;
        LARGE_INTEGER begin{};
        begin.QuadPart=started;
        const bool lockCue=d.moving==MapLocatorLock;
        if (lockCue && d.clampHigh==1.) {
            if (!fresh && Qpc()>=begin.QuadPart+int64_t(frequency*LocatorSeconds)) return S_OK;
            ComPtr<IDCompositionEffectGroup> effect;
            ComPtr<IDCompositionAnimation> opacity;
            constexpr double hold=.84, fade=LocatorSeconds-hold;
            HRESULT hr;
            if (FAILED(hr=comp->CreateEffectGroup(&effect)) ||
                FAILED(hr=comp->CreateAnimation(&opacity)) ||
                (!fresh && FAILED(hr=opacity->SetAbsoluteBeginTime(begin))) ||
                FAILED(hr=opacity->AddCubic(0,0.f,0,0,0)) ||
                FAILED(hr=opacity->AddCubic(hold,0.f,0,float(3/(fade*fade)),float(-2/(fade*fade*fade)))) ||
                FAILED(hr=opacity->End(LocatorSeconds,1.f)) ||
                FAILED(hr=effect->SetOpacity(opacity.Get()))) return hr;
            return visual->SetEffect(effect.Get());
        }
        const double t=lockCue?.55:LocatorSeconds;
        if (!fresh && Qpc()>=begin.QuadPart+int64_t(frequency*t)) return lockCue?S_OK:S_FALSE;
        const float initial=lockCue?1.6f:.48f;
        const float end=lockCue?1.f:.98f;
        const double grow=end-initial;
        HRESULT hr;
        if (FAILED(hr=comp->CreateScaleTransform(&scale)) ||
            FAILED(hr=comp->CreateAnimation(&extent)) ||
            (!fresh && FAILED(hr=extent->SetAbsoluteBeginTime(begin))) ||
            FAILED(hr=extent->AddCubic(0,initial,float(3*grow/t),float(-3*grow/(t*t)),float(grow/(t*t*t)))) ||
            FAILED(hr=extent->End(t,end)) ||
            FAILED(hr=scale->SetCenterX(d.w*.5f)) ||
            FAILED(hr=scale->SetCenterY(d.h*.5f)) ||
            FAILED(hr=scale->SetScaleX(extent.Get())) ||
            FAILED(hr=scale->SetScaleY(extent.Get())) ||
            FAILED(hr=visual->SetTransform(scale.Get()))) return hr;
        if (lockCue) return S_OK;
        ComPtr<IDCompositionEffectGroup> effect;
        ComPtr<IDCompositionAnimation> opacity;
        constexpr double fade=LocatorSeconds-.1;
        if (FAILED(hr=comp->CreateEffectGroup(&effect)) ||
            FAILED(hr=comp->CreateAnimation(&opacity)) ||
            (!fresh && FAILED(hr=opacity->SetAbsoluteBeginTime(begin))) ||
            FAILED(hr=opacity->AddCubic(0,1.f,0,0,0)) ||
            FAILED(hr=opacity->AddCubic(.1,1.f,0,float(-3/(fade*fade)),float(2/(fade*fade*fade)))) ||
            FAILED(hr=opacity->End(t,0.f)) ||
            FAILED(hr=effect->SetOpacity(opacity.Get()))) return hr;
        return visual->SetEffect(effect.Get());
    }

    HRESULT upload(VisualFrame& destination, const VisualFrame* previous, const Tile& tile) {
        HRESULT hr;
        const auto& d=tile.shape;
        Sprite sprite{};
        sprite.shape=d;
        if (d.actor) {
            const auto placement=destination.actorIndices.emplace(d.actor,destination.actors.size());
            sprite.actorIndex=placement.first->second;
            if (placement.second) {
                Actor actor{d.actor,d.actorNative};
                if (previous) {
                    const auto old=previous->actorIndices.find(d.actor);
                    if (old!=previous->actorIndices.end() && previous->actors[old->second].native==d.actorNative)
                        actor=previous->actors[old->second];
                }
                destination.actors.push_back(actor);
            }
        }
        auto sameTexture = [&](const VisualFrame& frame) -> std::shared_ptr<Texture> {
            const auto found=frame.textures.find(d.key);
            return found!=frame.textures.end() && found->second->w==d.w && found->second->h==d.h
                ? found->second : nullptr;
        };
        sprite.texture=sameTexture(destination);
        if (!sprite.texture && previous) sprite.texture=sameTexture(*previous);
        if (!sprite.texture) {
            sprite.texture=std::make_shared<Texture>();
            auto& t=*sprite.texture; t.key=d.key; t.w=d.w; t.h=d.h;
            if (FAILED(hr=comp->CreateSurface(d.w,d.h,DXGI_FORMAT_B8G8R8A8_UNORM,
                          DXGI_ALPHA_MODE_PREMULTIPLIED,&t.surface))) return hr;
            if (FAILED(hr=paintPixels(t.surface.Get(),d.w,d.h,tile.bytes.data()))) return hr;
        }
        destination.textures.emplace(d.key,sprite.texture);
        if (FAILED(hr=comp->CreateVisual(&sprite.visual)) ||
            FAILED(hr=sprite.visual->SetContent(sprite.texture->surface.Get())) ||
            FAILED(hr=sprite.visual->SetOffsetX(float(d.x))) ||
            FAILED(hr=sprite.visual->SetOffsetY(float(d.y)))) return hr;
        if (d.moving==1 && !d.actor && FAILED(hr=sprite.visual->SetTransform(destination.movement[d.view].Get()))) return hr;
        if (d.moving>=MapLocator && d.clampLow==0.) {
            // Explicit elapsed-time inputs remain available to native diagnostics.
            const HRESULT animated=locatorEffect(sprite.visual.Get(),d,static_cast<int64_t>(d.worldAnchor));
            if (animated!=S_OK && d.moving==MapLocator) return S_OK;
            if (FAILED(animated)) sprite.visual->SetTransform(static_cast<IDCompositionTransform*>(nullptr));
        }
        if (d.moving==WarningWave) {
            ComPtr<IDCompositionVisual2> lane;
            ComPtr<IDCompositionAnimation> animation;
            LARGE_INTEGER begin{};
            begin.QuadPart=static_cast<int64_t>(d.worldAnchor);
            const float end=d.x<d.clampLow?float(d.clampHigh):float(d.clampLow-d.w);
            if (FAILED(hr=comp->CreateVisual(&lane)) ||
                FAILED(hr=lane->SetClip(D2D_RECT_F{float(d.clampLow),float(d.y),float(d.clampHigh),float(d.y+d.h)})) ||
                FAILED(hr=comp->CreateAnimation(&animation)) ||
                FAILED(hr=animation->SetAbsoluteBeginTime(begin)) ||
                FAILED(hr=animation->AddCubic(0,float(d.x),float((end-d.x)/WarningSeconds),0,0)) ||
                FAILED(hr=animation->End(WarningSeconds,end)) ||
                FAILED(hr=sprite.visual->SetOffsetX(animation.Get())) ||
                FAILED(hr=lane->AddVisual(sprite.visual.Get(),TRUE,nullptr)) ||
                FAILED(hr=destination.views[d.view]->AddVisual(lane.Get(),TRUE,nullptr))) return hr;
        } else {
            // With a null reference, FALSE places a visual in front of all
            // siblings. Leave the ordinary HUD ordering as it was.
            const BOOL insertAbove=d.moving>=MapLocator?FALSE:TRUE;
            if (FAILED(hr=destination.views[d.view]->AddVisual(sprite.visual.Get(),insertAbove,nullptr))) return hr;
        }
        destination.bytes+=tile.bytes.size()*4;
        destination.sprites.push_back(std::move(sprite));
        return S_OK;
    }

    HRESULT armLocators(VisualFrame& frame) {
        if (locatorEpoch!=frame.scene.epoch) {
            locatorEpoch=frame.scene.epoch;
            locatorClocks={};
        }
        // Let DirectComposition start a new cue at phase zero on the first
        // presented frame. Replacement frames inherit its clock instead.
        const auto now=Qpc();
        std::array<bool,2> fresh{};
        for (auto& sprite:frame.sprites) {
            const auto& d=sprite.shape;
            if (d.moving<MapLocator || d.clampLow==0.) continue;
            auto& clock=locatorClocks[d.view];
            if (clock.event!=d.clampLow) {
                clock={d.clampLow,now};
                fresh[d.view]=true;
                if (diagnostic) ++frame.locatorStarts;
            }
            const HRESULT animated=locatorEffect(sprite.visual.Get(),d,clock.started,fresh[d.view]);
            if (diagnostic && d.moving==MapLocator && animated==S_OK) ++frame.locatorWaves;
            if (animated==S_FALSE) {
                const HRESULT hidden=sprite.visual->SetContent(nullptr);
                if (FAILED(hidden)) return hidden;
            } else if (FAILED(animated)) {
                // Keep the locator visible if an animation object is unavailable.
                sprite.visual->SetTransform(static_cast<IDCompositionTransform*>(nullptr));
            }
        }
        return S_OK;
    }

    void updateActor(Actor& actor) {
        const auto read = [&](uintptr_t address, void* dst, size_t size) {
            SIZE_T copied=0;
            return HudUserPointer(address) && size<=160 &&
                ReadProcessMemory(process,reinterpret_cast<LPCVOID>(address),dst,size,&copied) && copied==size;
        };
        uintptr_t native=0, after=0, object=0;
        struct GameObjectHeader { uintptr_t components; uint8_t unused[0x1F]; uint8_t active; } objectHeader{};
        static_assert(offsetof(GameObjectHeader,active)==0x27);
        double pose[3]{};
        // The published frame owns a managed/native pair. Never follow a
        // recycled actor or infer a new object's position from the old label.
        const bool valid=read(actor.managed+0x10,&native,sizeof(native)) && native==actor.native &&
            read(native+0x20,&object,sizeof(object)) && read(object+0x20,&objectHeader,sizeof(objectHeader)) &&
            objectHeader.active==1 && HudReadTransformComponents(read,objectHeader.components,pose) &&
            read(actor.managed+0x10,&after,sizeof(after)) && after==native && std::isfinite(pose[0]);
        actor.previous=valid?actor.current:ActorPose{};
        actor.current=valid?ActorPose{Qpc(),pose[0]}:ActorPose{};
    }

    void sampleActors(VisualFrame& vf) {
        if (!process || vf.actors.empty()) return;
        const auto deadline=Qpc()+std::min(frequency/1000,frequency/vf.scene.rate/4);
        nextActor%=vf.actors.size();
        // Most scenes fit in one pass. Dense scenes resume at the next actor
        // so a large roster cannot hold up the camera or starve its tail.
        for (size_t n=0; n<vf.actors.size(); ++n) {
            updateActor(vf.actors[nextActor]);
            nextActor=(nextActor+1)%vf.actors.size();
            if (Qpc()>=deadline) break;
        }
    }

    HRESULT position(VisualFrame& vf, const Sample& use, bool& changed) {
        const int64_t now=Qpc();
        HRESULT hr;
        for (int i=0; i<vf.scene.viewCount; ++i) {
            const View& v=vf.scene.views[i];
            if (!v.camera && process) continue;
            // A fractional-pixel span change only needs recentering. Keep
            // fixed tiles on a real zoom while Python prepares new world art.
            const double spanDelta=use.span[i]-v.span;
            const double alignedLeft=use.left[i]+spanDelta*.5;
            const bool valid=use.stamp && std::abs(spanDelta)*v.w<=v.span*.5 &&
                std::abs(alignedLeft-v.left)<v.span/3 &&
                std::isfinite(use.terrain[i]) && std::abs(use.terrain[i]-v.terrain)<.333;
            const int dx=valid ? int(std::nearbyint(v.w*v.left/v.span)-
                                    std::nearbyint(v.w*alignedLeft/v.span)) : 0;
            const int dy=valid ? int(std::nearbyint(v.h*use.terrain[i])-
                                    std::nearbyint(v.h*v.terrain)) : 0;
            if (dx!=vf.offsets[i]) {
                vf.offsets[i]=dx;
                if (FAILED(hr=vf.movement[i]->SetOffsetX(float(dx)))) return hr;
                changed=true;
            }
            if (dy!=vf.vertical[i]) {
                vf.vertical[i]=dy;
                if (FAILED(hr=vf.movement[i]->SetOffsetY(float(dy)))) return hr;
                changed=true;
            }
            if (valid!=vf.drawable[i]) {
                vf.drawable[i]=valid;
                changed=true;
            }
            for (auto& sprite:vf.sprites) {
                const auto& d=sprite.shape;
                if (d.view!=i || !d.moving || d.moving>=WarningWave) continue;
                int unitSlide=0;
                bool shown=valid && (!std::isfinite(d.worldAnchor) ||
                    (d.worldAnchor>=use.left[i] && d.worldAnchor<use.left[i]+use.span[i]));
                if (valid && d.actor) {
                    const auto& actor=vf.actors[sprite.actorIndex];
                    const auto& pose=actor.previous.stamp &&
                        std::abs(actor.previous.stamp-use.stamp)<std::abs(actor.current.stamp-use.stamp)
                        ? actor.previous : actor.current;
                    shown=actor.native==d.actorNative && pose.stamp && now-pose.stamp<=frequency*12/100 &&
                        pose.x>=use.left[i] && pose.x<use.left[i]+use.span[i] && std::abs(pose.x-d.actorX)<v.span/3;
                    // Quantize the actor relative to the camera, once. Rounding
                    // two independent offsets makes a co-moving label alternate by a pixel.
                    if (shown) unitSlide=int(std::nearbyint(v.w*(pose.x-use.left[i])/use.span[i])-
                                             std::nearbyint(v.w*(d.actorX-v.left)/v.span));
                }
                if (shown!=sprite.visible) {
                    sprite.visible=shown;
                    // DComp visuals only need to switch content on a validity transition.
                    if (FAILED(hr=sprite.visual->SetContent(shown?sprite.texture->surface.Get():nullptr))) return hr;
                    changed=true;
                }
                if (shown && (d.moving==2 || d.actor)) {
                    const int slide=d.actor ? unitSlide :
                        int(std::nearbyint(std::clamp(double(dx),d.clampLow,d.clampHigh)));
                    if (slide!=sprite.offset) {
                        sprite.offset=slide;
                        if (FAILED(hr=sprite.visual->SetOffsetX(float(d.x+slide)))) return hr;
                        changed=true;
                    }
                    if (dy!=sprite.vertical) {
                        sprite.vertical=dy;
                        if (FAILED(hr=sprite.visual->SetOffsetY(float(d.y+dy)))) return hr;
                        changed=true;
                    }
                }
            }
        }
        return S_OK;
    }

    HRESULT tick() {
        if (front && front->scene.epoch!=epoch.load()) {
            hide();
            HRESULT hr=root->RemoveAllVisuals();
            // The tag belongs to the root, not to an individual content frame.
            tagVisual.Reset();
            tagPixels.Reset();
            if (FAILED(hr) || FAILED(hr=comp->Commit())) return hr;
            front.reset();
            mapFront.reset();
            revision=0;
            mapRevision=0;
        }
        if (uploading && uploading->scene.epoch!=epoch.load()) { back.reset(); uploading.reset(); }
        if (!uploading) {
            std::lock_guard<std::mutex> guard(lock);
            uploading=std::move(pending);
        }
        if (!front && !uploading) return S_FALSE;
        const Scene& s=uploading?uploading->scene:front->scene;
        if (!matchingWindow(s,Qpc())) { hide(); return S_FALSE; }
        const auto started=Qpc();
        const auto period=frequency/s.rate;
        // Content wakes must not add irregular commits between display ticks.
        if (front && visible.load() && nextMotion>started+frequency/5000) {
            if (s.offsetSeconds>0) {
                int64_t ignored=0;
                cameraFor(s,ignored); // Only retain the extra sample for calibration.
            }
            return S_OK;
        }
        if (game && visible.load() && !StackOverGame(hwnd,game))
            return HRESULT_FROM_WIN32(GetLastError());
        const int64_t nextTick=nextMotion && started-nextMotion<period*2
            ? nextMotion+period : started+period;
        bool changed=false;
        bool published=false;
        bool publishedMap=false;
        HRESULT hr;
        if (uploading) {
            if (!back) {
                back=std::make_unique<VisualFrame>();
                if (FAILED(hr=createBack(*back,*uploading))) return hr;
            }
            const auto began=Qpc();
            while (back->nextTile<uploading->tiles.size()) {
                // A finished or unsupported effect can intentionally contribute no visual.
                if (FAILED(hr=upload(*back,front.get(),uploading->tiles[back->nextTile++]))) return hr;
                if (front && Qpc()-began>frequency/2000) break;
            }
            if (back->nextTile==uploading->tiles.size()) {
                if (back->scene.epoch!=epoch.load()) { back.reset(); uploading.reset(); return S_FALSE; }
                if (FAILED(hr=armLocators(*back)) ||
                    (front && FAILED(hr=root->RemoveVisual(front->root.Get()))) ||
                    FAILED(hr=root->AddVisual(back->root.Get(),FALSE,mapFront?mapFront->root.Get():nullptr))) return hr;
                const auto& n=back->scene;
                if (!front || front->scene.x!=n.x || front->scene.y!=n.y ||
                    front->scene.w!=n.w || front->scene.h!=n.h) {
                    if (!SetWindowPos(hwnd,nullptr,n.x,n.y,n.w,n.h,SWP_NOACTIVATE|SWP_NOZORDER))
                        return HRESULT_FROM_WIN32(GetLastError());
                }
                front=std::move(back);
                uploading.reset();
                changed=true;
                published=true;
            }
        }
        std::shared_ptr<Frame> map;
        if (front) {
            std::lock_guard<std::mutex> guard(lock);
            if (pendingMap && pendingMap->scene.epoch==front->scene.epoch) map=std::move(pendingMap);
        }
        if (map) {
            auto nextMap=std::make_unique<VisualFrame>();
            if (FAILED(hr=createBack(*nextMap,*map))) return hr;
            for (const auto& tile:map->tiles) {
                if (FAILED(hr=upload(*nextMap,mapFront.get(),tile))) return hr;
            }
            if (FAILED(hr=armLocators(*nextMap)) ||
                (mapFront && FAILED(hr=root->RemoveVisual(mapFront->root.Get()))) ||
                FAILED(hr=root->AddVisual(nextMap->root.Get(),TRUE,front->root.Get()))) return hr;
            mapFront=std::move(nextMap);
            changed=publishedMap=true;
        }
        // Capture after texture work, just before positioning/presenting.
        // Neither an older prepared frame nor a heavy map upload can force
        // a commit with the camera sampled at the start of the upload.
        int64_t expected=0;
        Sample sampled{};
        if (front) {
            sampleActors(*front);
            sampled=cameraFor(front->scene,expected);
            previousSelection=sampled;
            if (FAILED(hr=position(*front,sampled,changed))) return hr;
        }
        nextMotion=nextTick;
        if (front && (changed || !visible.load())) {
            if (front->scene.epoch!=epoch.load()) { hide(); return S_FALSE; }
            if (diagnostic && game && FAILED(hr=paintTag(commits.load()+1,published))) return hr;
            if (FAILED(hr=comp->Commit())) return hr;
            const int64_t now=Qpc();
            uint64_t seq=++commits;
            if (lastCommit && now-lastCommit>frequency*333/10000) ++longGaps;
            lastCommit=now;
            if (!visible.load()) {
                if (!StackOverGame(hwnd,game)) return HRESULT_FROM_WIN32(GetLastError());
                ShowWindow(hwnd,SW_SHOWNOACTIVATE);
                visible=1;
            }
            if (diagnostic && published) {
                locatorStarts+=front->locatorStarts;
                locatorWaves=front->locatorWaves;
            }
            if (publishedMap) {
                mapRevision=mapFront->scene.revision;
                ++mapCommits;
                if (diagnostic) {
                    locatorStarts+=mapFront->locatorStarts;
                    locatorWaves=mapFront->locatorWaves;
                }
            }
            revision=front->scene.revision;
            bytes=front->bytes+(back?back->bytes:0)+(mapFront?mapFront->bytes:0);
            if (diagnostic) {
                std::lock_guard<std::mutex> guard(traceLock);
                trace[traceWrite]={seq,front->scene.revision,now,sampled.stamp,expected,
                                  sampled.left[0],sampled.span[0]};
                traceWrite=(traceWrite+1)%trace.size();
                traceCount=std::min(traceCount+1,trace.size());
            }
        }
        return S_OK;
    }

    void run() noexcept {
        HRESULT hr=S_OK;
        try {
            hr=initialize();
            running=SUCCEEDED(hr);
            int64_t deadline=0;
            while (SUCCEEDED(hr) && !stopped) {
                hr=tick();
                if (FAILED(hr)) break;
                MSG msg{};
                while (PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)) {
                    TranslateMessage(&msg); DispatchMessageW(&msg);
                }
                const auto now=Qpc();
                const int rate=(front && visible)?front->scene.rate*(front->scene.offsetSeconds>0?2:1):
                    ((uploading && hr!=S_FALSE)?180:20);
                const int64_t period=frequency/rate;
                if (deadline<=now) deadline += (1+(now-deadline)/period)*period;
                if (deadline>now+period) deadline=now+period;
                LARGE_INTEGER due{};
                const bool scheduled=front && visible && nextMotion>now;
                const auto wakeAt=!scheduled ? deadline : (front->scene.offsetSeconds>0
                    ? std::min(deadline,nextMotion) : nextMotion);
                due.QuadPart=-std::max(int64_t{1},(wakeAt-now)*10000000/frequency);
                if (!SetWaitableTimer(timer,&due,0,nullptr,nullptr,FALSE)) {
                    hr=HRESULT_FROM_WIN32(GetLastError()); break;
                }
                HANDLE handles[]{wake,timer};
                if (WaitForMultipleObjects(2,handles,FALSE,INFINITE)==WAIT_FAILED) {
                    hr=HRESULT_FROM_WIN32(GetLastError()); break;
                }
            }
        } catch (...) { hr=E_OUTOFMEMORY; }
        result=hr;
        hide();
        if (hwnd) DestroyWindow(hwnd);
        if (context) context->ClearState();
        back.reset(); front.reset(); mapFront.reset(); uploading.reset();
        bytes=0;
        running=0;
    }
};

// The optional cursor is a small retained sprite on its own window thread.
// Moving it neither rasterizes HUD content nor depends on Tk's draw cadence.
struct PointerWindow {
    HWND game, hwnd = nullptr;
    std::atomic<HWND> panel{nullptr}, surface{nullptr};
    HANDLE stop = nullptr, timer = nullptr;
    std::thread thread;
    int scale = 0;
    bool shown = false;
    POINT last{};

    explicit PointerWindow(HWND window) : game(window) {}
    ~PointerWindow() {
        if (stop) SetEvent(stop);
        if (thread.joinable()) thread.join();
        if (timer) CloseHandle(timer);
        if (stop) CloseHandle(stop);
    }

    bool sprite(POINT point, int factor) {
        const int width = 30*factor, height = 38*factor;
        BITMAPINFO info{};
        info.bmiHeader.biSize = sizeof(info.bmiHeader);
        info.bmiHeader.biWidth = width;
        info.bmiHeader.biHeight = -height;
        info.bmiHeader.biPlanes = 1;
        info.bmiHeader.biBitCount = 32;
        void* bits = nullptr;
        HDC dc = CreateCompatibleDC(nullptr);
        HBITMAP bitmap = dc ? CreateDIBSection(dc,&info,DIB_RGB_COLORS,&bits,nullptr,0) : nullptr;
        if (!bitmap) {
            if (dc) DeleteDC(dc);
            return false;
        }
        auto* pixels = static_cast<uint32_t*>(bits);
        std::fill_n(pixels,width*height,0);
        HGDIOBJ old = SelectObject(dc,bitmap);
        HGDIOBJ pen = SelectObject(dc,GetStockObject(NULL_PEN));
        auto polygon = [&](auto pts, COLORREF color) {
            for (auto& p : pts) { p.x *= factor; p.y *= factor; }
            HBRUSH brush = CreateSolidBrush(color);
            if (!brush) return;
            HGDIOBJ previous = SelectObject(dc,brush);
            Polygon(dc,pts.data(),static_cast<int>(pts.size()));
            SelectObject(dc,previous);
            DeleteObject(brush);
        };
        polygon(std::array<POINT,7>{{{0,0},{0,29},{7,24},{12,36},{20,33},{15,22},{25,22}}},RGB(8,13,20));
        polygon(std::array<POINT,7>{{{2,2},{2,25},{8,20},{14,32},{17,31},{12,20},{20,20}}},RGB(255,241,184));
        polygon(std::array<POINT,4>{{{2,2},{2,18},{5,16},{5,5}}},RGB(70,220,240));
        GdiFlush();
        for (int i=0; i<width*height; ++i)
            if (pixels[i]&0xffffff) pixels[i] |= 0xff000000;
        POINT artOrigin{};
        SIZE size{width,height};
        point.x -= 2*factor;
        point.y -= 2*factor;
        BLENDFUNCTION blend{AC_SRC_OVER,0,255,AC_SRC_ALPHA};
        const BOOL ok = UpdateLayeredWindow(hwnd,nullptr,&point,&size,dc,&artOrigin,0,&blend,ULW_ALPHA);
        SelectObject(dc,pen);
        SelectObject(dc,old);
        DeleteObject(bitmap);
        DeleteDC(dc);
        return ok != FALSE;
    }

    int follow() {
        POINT point{}, origin{};
        RECT rect{};
        const HWND foreground=GetForegroundWindow(), search=panel.load();
        if ((!foreground || (foreground!=game && foreground!=search)) || IsIconic(game) ||
            !GetCursorPos(&point) || !GetClientRect(game,&rect) || !ClientToScreen(game,&origin) ||
            point.x<origin.x || point.y<origin.y || point.x>=origin.x+rect.right || point.y>=origin.y+rect.bottom) {
            if (shown) { ShowWindow(hwnd,SW_HIDE); shown=false; }
            return 40;
        }
        const HWND underneath=WindowFromPoint(point), map=surface.load();
        if ((!map || underneath!=map) &&
            (foreground!=game || (underneath!=game && GetAncestor(underneath,GA_ROOT)!=game))) {
            if (shown) { ShowWindow(hwnd,SW_HIDE); shown=false; }
            return 16;
        }
        const int factor = rect.bottom>=1800 ? 2 : 1;
        if (factor != scale) {
            if (!sprite(point,factor)) return 40;
            scale = factor;
        } else if (!shown || point.x!=last.x || point.y!=last.y) {
            SetWindowPos(hwnd,HWND_TOPMOST,point.x-2*scale,point.y-2*scale,0,0,SWP_NOACTIVATE|SWP_NOSIZE);
        }
        last = point;
        if (!shown) { ShowWindow(hwnd,SW_SHOWNOACTIVATE); shown=true; }
        return 8;
    }

    void run() {
        SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        const wchar_t* name=L"CrownwatchPointerR126";
        const HINSTANCE instance=GetModuleHandleW(nullptr);
        WNDCLASSW wc{};
        wc.hInstance=instance;
        wc.lpszClassName=name;
        wc.lpfnWndProc=HudWndProc;
        if (!RegisterClassW(&wc) && GetLastError()!=ERROR_CLASS_ALREADY_EXISTS) return;
        hwnd=CreateWindowExW(WS_EX_LAYERED|WS_EX_TRANSPARENT|WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW|WS_EX_TOPMOST,
                             name,L"",WS_POPUP|WS_DISABLED,0,0,1,1,nullptr,nullptr,instance,nullptr);
        if (!hwnd) return;
        const HANDLE handles[]{stop,timer};
        while (WaitForSingleObject(stop,0)==WAIT_TIMEOUT) {
            LARGE_INTEGER next{};
            const int delay=follow();
            next.QuadPart=-10000LL*delay;
            const bool armed=SetWaitableTimer(timer,&next,0,nullptr,nullptr,FALSE)!=FALSE;
            if (MsgWaitForMultipleObjectsEx(armed?2:1,handles,armed?INFINITE:delay,
                                            QS_ALLINPUT,MWMO_INPUTAVAILABLE)==WAIT_OBJECT_0) break;
            MSG msg{};
            while (PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)) DispatchMessageW(&msg);
        }
        DestroyWindow(hwnd);
    }
};

#define HUD_EXPORT extern "C" __declspec(dllexport)
HUD_EXPORT unsigned HudPresenterVersion() { return 0x01000009; }

HUD_EXPORT void HudSetFocus(Presenter* p, HWND panel, BOOL active) {
    if (!p) return;
    DWORD pid = 0;
    if (panel) GetWindowThreadProcessId(panel, &pid);
    if (pid != GetCurrentProcessId()) panel = nullptr;
    const bool changed = p->auxiliary.exchange(panel) != panel;
    if (p->surfaceActive.exchange(active!=FALSE) != (active!=FALSE) || changed) SetEvent(p->wake);
}
HUD_EXPORT PointerWindow* HudPointerCreate(HWND game) {
    try {
        if (!game || !IsWindow(game)) return nullptr;
        auto pointer=std::make_unique<PointerWindow>(game);
        pointer->stop=CreateEventW(nullptr,TRUE,FALSE,nullptr);
        pointer->timer=CreateWaitableTimerExW(nullptr,nullptr,CREATE_WAITABLE_TIMER_HIGH_RESOLUTION,
                                             TIMER_MODIFY_STATE|SYNCHRONIZE);
        if (!pointer->timer) pointer->timer=CreateWaitableTimerW(nullptr,FALSE,nullptr);
        if (!pointer->stop || !pointer->timer) return nullptr;
        pointer->thread=std::thread([owner=pointer.get()] { owner->run(); });
        return pointer.release();
    } catch (...) { return nullptr; }
}
HUD_EXPORT void HudPointerDestroy(PointerWindow* pointer) { delete pointer; }
HUD_EXPORT void HudPointerSetInput(PointerWindow* pointer, HWND panel, HWND surface) {
    if (!pointer) return;
    auto ownWindow=[](HWND hwnd) -> HWND {
        DWORD pid=0;
        if (hwnd) GetWindowThreadProcessId(hwnd,&pid);
        return pid==GetCurrentProcessId()?hwnd:nullptr;
    };
    pointer->panel.store(ownWindow(panel));
    pointer->surface.store(ownWindow(surface));
}
HUD_EXPORT Presenter* HudCreate(HWND game, HANDLE process, int diagnostic) {
    try {
        auto p=std::make_unique<Presenter>();
        p->game=game;
        p->diagnostic=diagnostic!=0;
        if (game) {
            if (!process || !DuplicateHandle(GetCurrentProcess(),process,GetCurrentProcess(),&p->process,
                                  PROCESS_VM_READ|PROCESS_QUERY_LIMITED_INFORMATION,FALSE,0)) return nullptr;
            p->gamePid=GetProcessId(p->process);
            if (!p->gamePid) return nullptr;
        } else if (!diagnostic || process) return nullptr;
        p->wake=CreateEventW(nullptr,FALSE,FALSE,nullptr);
        p->timer=CreateWaitableTimerExW(nullptr,nullptr,CREATE_WAITABLE_TIMER_HIGH_RESOLUTION,
                                       TIMER_MODIFY_STATE|SYNCHRONIZE);
        if (!p->timer) p->timer=CreateWaitableTimerW(nullptr,FALSE,nullptr);
        if (!p->wake || !p->timer || !p->frequency) return nullptr;
        p->worker=std::thread([owner=p.get()] { owner->run(); });
        return p.release();
    } catch (...) { return nullptr; }
}
HUD_EXPORT void HudDestroy(Presenter* p) { delete p; }
HUD_EXPORT void HudInvalidate(Presenter* p, uint64_t epoch) {
    if (!p) return;
    p->epoch=epoch;
    {
        std::lock_guard<std::mutex> lock(p->lock);
        p->pending.reset();
        p->pendingMap.reset();
    }
    SetEvent(p->wake);
}
static int QueueFrame(Presenter* p, const Scene* s, const TileSource* data, unsigned count, bool map) {
    if (!p || !s || (count && !data) || count>TileLimit+LocatorTileLimit || s->epoch!=p->epoch.load() ||
        s->viewCount<1 || s->viewCount>2 || s->rate<20 || s->rate>180 || s->w<1 || s->h<1 ||
        s->w>8192 || s->h>8192 || !std::isfinite(s->offsetSeconds) ||
        s->offsetSeconds<0 || s->offsetSeconds>.1 || FAILED(p->result.load())) return 0;
    try {
        auto frame=std::make_shared<Frame>();
        frame->scene=*s;
        for (int i=0;i<s->viewCount;++i) {
            const auto& v=s->views[i];
            if (v.x<0 || v.y<0 || v.w<1 || v.h<1 || v.w>s->w-v.x || v.h>s->h-v.y ||
                !std::isfinite(v.left) || !(v.span>0 && v.span<2000) || !std::isfinite(v.terrain)) return 0;
        }
        frame->tiles.reserve(count);
        size_t ordinaryTiles=0, ordinaryBytes=0, trackedTiles=0;
        std::array<unsigned,2> locatorTypes{};
        for (unsigned i=0;i<count;++i) {
            const auto& d=data[i];
            if (d.view<0 || d.view>=s->viewCount || !d.pixels || d.moving<0 || d.moving>MapLocatorLock ||
                (map && (d.moving==1 || d.moving==2)) ||
                d.w<1 || unsigned(d.w)>TileSide || d.h<1 || unsigned(d.h)>TileSide ||
                d.x < -8192 || d.x>8192 || d.y < -8192 || d.y>8192 ||
                (d.moving==2 && (!std::isfinite(d.clampLow) || !std::isfinite(d.clampHigh) ||
                                 d.clampLow>d.clampHigh))) return 0;
            if (d.actor && (map || d.moving!=1 || !HudUserPointer(d.actor) ||
                    !HudUserPointer(d.actorNative) || !std::isfinite(d.actorX) || ++trackedTiles>32)) return 0;
            if (d.moving==WarningWave && (!std::isfinite(d.clampLow) || !std::isfinite(d.clampHigh) ||
                d.clampLow<0 || d.clampHigh<=d.clampLow || d.clampHigh>s->views[d.view].w ||
                !std::isfinite(d.worldAnchor) || d.worldAnchor<0 || d.worldAnchor>=WarningSeconds ||
                d.h>10 || d.w>300 || d.y<0 || d.y+d.h>s->views[d.view].h)) return 0;
            if (d.moving>=MapLocator && (d.w>144 || d.h>144 || d.x+d.w<=0 || d.y+d.h<=0 ||
                d.x>=s->views[d.view].w || d.y>=s->views[d.view].h ||
                !std::isfinite(d.clampLow) || d.clampLow<0. ||
                (d.clampHigh!=0. && !(d.moving==MapLocatorLock && d.clampHigh==1.)) || !std::isfinite(d.worldAnchor) ||
                d.worldAnchor<0 || d.worldAnchor>=(d.moving==MapLocatorLock?LocatorLifetime:LocatorSeconds))) return 0;
            const size_t pixels=size_t(d.w)*d.h;
            if (d.moving>=MapLocator) {
                const auto kind=1u<<(d.moving-MapLocator);
                if (locatorTypes[d.view]&kind) return 0;
                locatorTypes[d.view]|=kind;
            } else {
                ordinaryBytes+=pixels*4;
                if (++ordinaryTiles>TileLimit || ordinaryBytes>CpuLimit) return 0;
            }
            frame->bytes+=pixels*4;
            auto tile=Tile{d,{d.pixels,d.pixels+pixels}};
            if (d.moving>=WarningWave) tile.shape.worldAnchor=double(Qpc()) - d.worldAnchor*p->frequency;
            tile.shape.pixels=nullptr;
            frame->tiles.push_back(std::move(tile));
        }
        {
            std::lock_guard<std::mutex> lock(p->lock);
            if (s->epoch!=p->epoch.load()) return 0;
            (map?p->pendingMap:p->pending)=std::move(frame);
        }
        SetEvent(p->wake);
        return 1;
    } catch (...) { return 0; }
}
HUD_EXPORT int HudPublish(Presenter* p, const Scene* s, const TileSource* data, unsigned count) {
    return QueueFrame(p,s,data,count,false);
}
HUD_EXPORT int HudPublishMap(Presenter* p, const Scene* s, const TileSource* data, unsigned count) {
    return QueueFrame(p,s,data,count,true);
}
HUD_EXPORT void HudGetState(Presenter* p, State* out) {
    if (p && out) *out={p->revision,p->commits,p->longGaps,p->bytes,p->result,p->visible,p->running,
                       p->locatorStarts,p->locatorWaves,p->mapRevision,p->mapCommits};
}
HUD_EXPORT unsigned HudTakeTrace(Presenter* p, Trace* out, unsigned capacity) {
    if (!p || !p->diagnostic || !out) return 0;
    std::lock_guard<std::mutex> guard(p->traceLock);
    const auto n=std::min(size_t(capacity),p->traceCount);
    const auto begin=(p->traceWrite+p->trace.size()-p->traceCount)%p->trace.size();
    for (size_t i=0;i<n;++i) out[i]=p->trace[(begin+i)%p->trace.size()];
    p->traceCount-=n;
    return unsigned(n);
}

struct RasterRect { int x,y,w,h; uint32_t* pixels; };

constexpr unsigned RasterMaxBands=4;
constexpr size_t RasterBandPenalty=64*1024;
struct RasterBand {
    unsigned begin, end;
    int left, top, right, bottom;
    size_t destY;
};

// Copy Crownwatch's own canvas, with one DC/DIB/GDI synchronization. Vertically
// separated requests may pack into up to four tight bands instead of copying
// the empty pixels between the top HUD, scene markers, and bottom HUD. The plan
// only cuts at a vertical gap, charges 64K pixels per additional band, and
// leaves a single-band request on the original contiguous fast path.
HUD_EXPORT int HudRasterMany(HWND canvas, const RasterRect* requests, unsigned n) {
    DWORD owner=0;
    GetWindowThreadProcessId(canvas,&owner);
    RECT rect{};
    if (owner!=GetCurrentProcessId() || !GetClientRect(canvas,&rect) || !requests ||
        !n || n>TileLimit || size_t(rect.right)*rect.bottom>CpuLimit/4) return -1;
    for (unsigned i=0;i<n;++i) {
        const auto& r=requests[i];
        if (!r.pixels || r.w<1 || r.h<1 || r.x<0 || r.y<0 ||
            r.w>rect.right-r.x || r.h>rect.bottom-r.y) return -2;
    }
    std::array<unsigned,TileLimit> order{};
    for (unsigned i=0;i<n;++i) order[i]=i;
    std::sort(order.begin(),order.begin()+n,[&](unsigned a,unsigned b) {
        if (requests[a].y!=requests[b].y) return requests[a].y<requests[b].y;
        return requests[a].x<requests[b].x;
    });
    std::array<int,TileLimit> prefixBottom{};
    for (unsigned i=0;i<n;++i) {
        const auto& r=requests[order[i]];
        prefixBottom[i]=std::max(i?prefixBottom[i-1]:0,r.y+r.h);
    }
    const size_t INF=SIZE_MAX/4;
    std::array<std::array<size_t,TileLimit+1>,RasterMaxBands+1> best{};
    std::array<std::array<int,TileLimit+1>,RasterMaxBands+1> parent{};
    for (auto& row:best) row.fill(INF);
    for (auto& row:parent) row.fill(-1);
    best[0][0]=0;
    for (unsigned k=1;k<=RasterMaxBands;++k) {
        for (unsigned end=1;end<=n;++end) {
            int left=0, right=0, bottom=0;
            for (int signedIndex=int(end)-1;signedIndex>=0;--signedIndex) {
                const unsigned start=unsigned(signedIndex);
                const auto& r=requests[order[start]];
                left=start+1==end?r.x:std::min(left,r.x);
                right=start+1==end?r.x+r.w:std::max(right,r.x+r.w);
                bottom=start+1==end?r.y+r.h:std::max(bottom,r.y+r.h);
                if (start && requests[order[start]].y<=prefixBottom[start-1]) continue;
                const size_t previous=best[k-1][start];
                if (previous==INF) continue;
                const size_t area=size_t(right-left)*size_t(bottom-requests[order[start]].y);
                const size_t cost=previous+area+(k>1?RasterBandPenalty:0);
                if (cost<best[k][end]) {
                    best[k][end]=cost;
                    parent[k][end]=int(start);
                }
            }
        }
    }
    unsigned chosen=1;
    for (unsigned k=2;k<=RasterMaxBands;++k)
        if (best[k][n]<best[chosen][n]) chosen=k;
    std::array<std::pair<unsigned,unsigned>,RasterMaxBands> slices{};
    unsigned cursor=n, sliceCount=0;
    for (unsigned k=chosen;k>0;--k) {
        const int start=parent[k][cursor];
        if (start<0 || unsigned(start)>=cursor || sliceCount>=RasterMaxBands) return -5;
        slices[sliceCount++]={unsigned(start),cursor};
        cursor=unsigned(start);
    }
    if (cursor || sliceCount!=chosen) return -5;
    std::reverse(slices.begin(),slices.begin()+sliceCount);
    std::array<RasterBand,RasterMaxBands> bands{};
    std::array<const RasterBand*,TileLimit> owners{};
    int maxBandW=0;
    size_t totalRows=0;
    for (unsigned bi=0;bi<sliceCount;++bi) {
        const unsigned start=slices[bi].first, end=slices[bi].second;
        const auto& first=requests[order[start]];
        RasterBand b{start,end,first.x,first.y,first.x+first.w,first.y+first.h,totalRows};
        for (unsigned p=start+1;p<end;++p) {
            const auto& r=requests[order[p]];
            b.left=std::min(b.left,r.x); b.right=std::max(b.right,r.x+r.w);
            b.bottom=std::max(b.bottom,r.y+r.h);
        }
        const size_t bandW=size_t(b.right-b.left), bandH=size_t(b.bottom-b.top);
        if (!bandW || !bandH || bandH>SIZE_MAX-totalRows) return -2;
        maxBandW=std::max(maxBandW,b.right-b.left);
        totalRows+=bandH;
        if (bandW*bandH>CpuLimit/4 || size_t(maxBandW)*totalRows>CpuLimit/4) return -2;
        for (unsigned p=start;p<end;++p) owners[order[p]]=&bands[bi];
        bands[bi]=b;
    }
    if (!maxBandW || !totalRows) return -2;
    for (unsigned i=0;i<n;++i) if (!owners[i]) return -5;
    auto dc=CreateCompatibleDC(nullptr);
    if (!dc) return -3;
    BITMAPINFO info{};
    info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
    info.bmiHeader.biWidth=maxBandW; info.bmiHeader.biHeight=-int(totalRows);
    info.bmiHeader.biPlanes=1; info.bmiHeader.biBitCount=32;
    void* raw=nullptr;
    HBITMAP bitmap=CreateDIBSection(dc,&info,DIB_RGB_COLORS,&raw,nullptr,0);
    bool ok=false;
    if (bitmap && raw) {
        auto old=SelectObject(dc,bitmap);
        HDC window=GetDC(canvas);
        auto source=static_cast<uint32_t*>(raw);
        if (window) {
            ok=true;
            for (unsigned bi=0;bi<sliceCount && ok;++bi) {
                const auto& b=bands[bi];
                const size_t bw=size_t(b.right-b.left), bh=size_t(b.bottom-b.top);
                auto* dest=source+b.destY*size_t(maxBandW);
                if (bw==size_t(maxBandW))
                    std::fill_n(dest,bw*bh,uint32_t{0x010101});
                else for (size_t row=0;row<bh;++row)
                    std::fill_n(dest+row*size_t(maxBandW),bw,uint32_t{0x010101});
                ok=BitBlt(dc,0,int(b.destY),int(bw),int(bh),window,b.left,b.top,SRCCOPY)!=0;
            }
            ReleaseDC(canvas,window);
        }
        GdiFlush();
        if (ok) {
            for (unsigned i=0;i<n;++i) {
                const auto& r=requests[i];
                const auto& b=*owners[i];
                auto out=r.pixels;
                for (int row=0;row<r.h;++row) {
                    const auto* scan=source+(b.destY+size_t(r.y-b.top+row))*size_t(maxBandW)+
                                     size_t(r.x-b.left);
                    for (int col=0;col<r.w;++col) {
                        const uint32_t rgb=scan[col]&0xffffff;
                        *out++=rgb==0x010101 ? 0 : rgb|0xff000000;
                    }
                }
            }
        }
        SelectObject(dc,old);
    }
    if (bitmap) DeleteObject(bitmap);
    DeleteDC(dc);
    return ok ? 1 : -4;
}

HUD_EXPORT int HudRaster(HWND canvas, int x, int y, int w, int h, uint32_t* out) {
    const RasterRect request{x,y,w,h,out};
    return HudRasterMany(canvas,&request,1);
}
