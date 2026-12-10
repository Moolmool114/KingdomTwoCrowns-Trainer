// An event-driven DirectComposition layer for Crownwatch's own section viewport.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <dcomp.h>
#include <dxgi1_2.h>
#include <wrl/client.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>
#include "wave_vs.h"
#include "wave_ps.h"

using Microsoft::WRL::ComPtr;
using Clock = std::chrono::steady_clock;
#define API extern "C" __declspec(dllexport)
constexpr size_t MaxPixels = 2'000'000;
constexpr float Duration = 1.35f;
constexpr DXGI_FORMAT PixelFormat = DXGI_FORMAT_B8G8R8A8_UNORM;

static bool OwnWindow(HWND window) {
    DWORD process = 0;
    return GetWindowThreadProcessId(window, &process) && process == GetCurrentProcessId();
}

static bool ClearOfOtherWindows(HWND window, RECT area) {
    auto top = GetAncestor(window, GA_ROOT);
    const auto foreground = GetForegroundWindow();
    if (foreground && foreground != top) return false;
    for (int depth = 0; depth < 128; ++depth) {
        top = GetWindow(top, GW_HWNDPREV);
        if (!top) return true;
        if (!IsWindowVisible(top) || IsIconic(top)) continue;
        RECT rectangle = {}, intersection = {};
        if (!GetWindowRect(top, &rectangle) || IntersectRect(&intersection, &area, &rectangle))
            return false;
    }
    return false;
}

struct Region {
    int x, y, width, height;
    float sourceX, sourceY, red, green, blue, enabled, overlay;
};
static_assert(sizeof(Region) == 44);

struct Constants {
    float width, height, sourceX, sourceY;
    float red, green, blue, enabled;
    float time, reach, band, overlay;
};
static_assert(sizeof(Constants) == 48);

API unsigned WaveVersion() { return 2; }

API int WaveCapture(HWND frame, int x, int y, int width, int height, uint32_t* target) {
    RECT bounds = {};
    if (!OwnWindow(frame) || !IsWindowVisible(frame) || !GetClientRect(frame, &bounds) ||
        !target || width <= 0 || height <= 0 || size_t(width)*height > MaxPixels ||
        x < 0 || y < 0 || width > bounds.right-x || height > bounds.bottom-y) return 0;
    POINT origin = {x,y};
    if (!ClientToScreen(frame, &origin)) return 0;
    const RECT area = {origin.x,origin.y,origin.x+width,origin.y+height};
    if (!ClearOfOtherWindows(frame,area)) return 0;
    HDC dc = CreateCompatibleDC(nullptr);
    if (!dc) return 0;
    BITMAPINFO info = {};
    info.bmiHeader.biSize = sizeof(info.bmiHeader);
    info.bmiHeader.biWidth = width;
    info.bmiHeader.biHeight = -height;
    info.bmiHeader.biPlanes = 1;
    info.bmiHeader.biBitCount = 32;
    void* bytes = nullptr;
    auto bitmap = CreateDIBSection(dc, &info, DIB_RGB_COLORS, &bytes, nullptr, 0);
    bool valid = false;
    if (bitmap && bytes) {
        const auto original = SelectObject(dc, bitmap);
        if (original && original != HGDI_ERROR) {
            auto pixels = static_cast<uint32_t*>(bytes);
            const size_t count = size_t(width)*height;
            static constexpr uint32_t unpainted = 0x7ff20ca9;
            std::fill_n(pixels, count, unpainted);
            HDC client = GetDC(frame);
            const BOOL painted = client && BitBlt(dc,0,0,width,height,client,x,y,SRCCOPY);
            if (client) ReleaseDC(frame,client);
            GdiFlush();
            const auto missing = std::count(pixels, pixels+count, unpainted);
            if (painted && size_t(missing) < std::max<size_t>(1,count/100) &&
                ClearOfOtherWindows(frame,area)) {
                const uint32_t matte = *std::find_if(pixels, pixels+count,
                    [](uint32_t pixel){ return pixel != unpainted; });
                std::transform(pixels, pixels+count, target, [matte](uint32_t pixel){
                    return (pixel == unpainted ? matte : pixel) | 0xff000000;
                });
                valid = true;
            }
            SelectObject(dc, original);
        }
    }
    if (bitmap) DeleteObject(bitmap);
    DeleteDC(dc);
    return valid;
}

struct Request {
    Region region;
    Clock::time_point submitted;
    std::vector<uint32_t> before, after;
};

class Renderer {
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    ComPtr<IDXGIFactory2> factory;
    ComPtr<IDCompositionDevice> composition;
    ComPtr<IDCompositionTarget> target;
    ComPtr<IDCompositionVisual> visual;
    ComPtr<ID3D11VertexShader> vertex;
    ComPtr<ID3D11PixelShader> pixel;
    ComPtr<ID3D11Buffer> constants;
    ComPtr<ID3D11SamplerState> sampler;

public:
    HRESULT Initialize(HWND viewport) {
        HRESULT result = D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr,
            D3D11_CREATE_DEVICE_BGRA_SUPPORT | D3D11_CREATE_DEVICE_SINGLETHREADED,
            nullptr, 0, D3D11_SDK_VERSION, &device, nullptr, &context);
        if (FAILED(result)) return result;
        ComPtr<IDXGIDevice> dxgi;
        ComPtr<IDXGIAdapter> adapter;
        if (FAILED(result = device.As(&dxgi)) ||
            FAILED(result = dxgi->GetAdapter(&adapter)) ||
            FAILED(result = adapter->GetParent(IID_PPV_ARGS(&factory))) ||
            FAILED(result = DCompositionCreateDevice(dxgi.Get(), IID_PPV_ARGS(&composition))) ||
            FAILED(result = composition->CreateTargetForHwnd(viewport, TRUE, &target)) ||
            FAILED(result = composition->CreateVisual(&visual)) ||
            FAILED(result = device->CreateVertexShader(CwWaveVS, sizeof(CwWaveVS), nullptr, &vertex)) ||
            FAILED(result = device->CreatePixelShader(CwWavePS, sizeof(CwWavePS), nullptr, &pixel))) return result;
        D3D11_BUFFER_DESC buffer = {};
        buffer.ByteWidth = sizeof(Constants);
        buffer.Usage = D3D11_USAGE_DEFAULT;
        buffer.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        if (FAILED(result = device->CreateBuffer(&buffer, nullptr, &constants))) return result;
        D3D11_SAMPLER_DESC filter = {};
        filter.Filter = D3D11_FILTER_MIN_MAG_LINEAR_MIP_POINT;
        filter.AddressU = filter.AddressV = filter.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
        filter.ComparisonFunc = D3D11_COMPARISON_NEVER;
        filter.MaxLOD = D3D11_FLOAT32_MAX;
        return device->CreateSamplerState(&filter, &sampler);
    }

    struct Frames {
        ComPtr<IDXGISwapChain1> swap;
        ComPtr<ID3D11RenderTargetView> target;
        ComPtr<ID3D11ShaderResourceView> before, after;
        Constants uniform = {};
    };

    HRESULT Prepare(const Request& request, Frames& frame) {
        const auto& r = request.region;
        DXGI_SWAP_CHAIN_DESC1 swap = {};
        swap.Width = r.width;
        swap.Height = r.height;
        swap.Format = PixelFormat;
        swap.SampleDesc.Count = 1;
        swap.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
        swap.BufferCount = 2;
        swap.Scaling = DXGI_SCALING_STRETCH;
        swap.SwapEffect = DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL;
        swap.AlphaMode = DXGI_ALPHA_MODE_PREMULTIPLIED;
        ComPtr<ID3D11Texture2D> backBuffer;
        HRESULT result = S_OK;
        if (FAILED(result = factory->CreateSwapChainForComposition(device.Get(), &swap, nullptr, &frame.swap)) ||
            FAILED(result = frame.swap->GetBuffer(0, IID_PPV_ARGS(&backBuffer))) ||
            FAILED(result = device->CreateRenderTargetView(backBuffer.Get(), nullptr, &frame.target)) ||
            FAILED(result = Upload(r, request.after.data(), frame.after))) return result;
        if (r.overlay > .5f) frame.before = frame.after;
        else if (FAILED(result = Upload(r, request.before.data(), frame.before))) return result;
        const float reach = std::hypot(std::max(r.sourceX, r.width-r.sourceX),
                                      std::max(r.sourceY, r.height-r.sourceY));
        const float band = std::clamp(0.10f * std::min(r.width,r.height), 19.0f, 72.0f);
        frame.uniform = {float(r.width),float(r.height),r.sourceX,r.sourceY,
                          r.red,r.green,r.blue,r.enabled,0,reach+2.7f*band,band,r.overlay};
        return S_OK;
    }

    HRESULT Upload(const Region& region, const uint32_t* source,
                   ComPtr<ID3D11ShaderResourceView>& view) {
        D3D11_TEXTURE2D_DESC shape = {};
        shape.Width = region.width;
        shape.Height = region.height;
        shape.MipLevels = shape.ArraySize = 1;
        shape.Format = PixelFormat;
        shape.SampleDesc.Count = 1;
        shape.Usage = D3D11_USAGE_IMMUTABLE;
        shape.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        const D3D11_SUBRESOURCE_DATA data = {source, UINT(region.width * 4), 0};
        ComPtr<ID3D11Texture2D> texture;
        HRESULT result = device->CreateTexture2D(&shape, &data, &texture);
        if (FAILED(result)) return result;
        return device->CreateShaderResourceView(texture.Get(), nullptr, &view);
    }

    void Draw(Frames& frame, float time) {
        frame.uniform.time = time;
        auto targetView = frame.target.Get();
        context->OMSetRenderTargets(1, &targetView, nullptr);
        D3D11_VIEWPORT area = {0,0,frame.uniform.width,frame.uniform.height,0,1};
        context->RSSetViewports(1, &area);
        auto block = constants.Get();
        auto filter = sampler.Get();
        ID3D11ShaderResourceView* art[] = {frame.before.Get(),frame.after.Get()};
        context->UpdateSubresource(block, 0, nullptr, &frame.uniform, 0, 0);
        context->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        context->VSSetShader(vertex.Get(), nullptr, 0);
        context->PSSetShader(pixel.Get(), nullptr, 0);
        context->PSSetConstantBuffers(0, 1, &block);
        context->PSSetSamplers(0, 1, &filter);
        context->PSSetShaderResources(0, 2, art);
        context->Draw(3, 0);
    }

    HRESULT Show(const Region& r, IDXGISwapChain1* chain) {
        HRESULT result = S_OK;
        if (FAILED(result = visual->SetOffsetX(float(r.x))) ||
            FAILED(result = visual->SetOffsetY(float(r.y))) ||
            FAILED(result = visual->SetContent(chain)) ||
            FAILED(result = target->SetRoot(visual.Get()))) return result;
        return composition->Commit();
    }

    void Hide() {
        target->SetRoot(nullptr);
        visual->SetContent(nullptr);
        composition->Commit();
        context->ClearState();
        context->Flush();
    }
};

struct WaveState {
    LONG result, ready, active, frames, effects;
};

class Player {
    HWND viewport;
    std::mutex mutex;
    std::condition_variable signal;
    std::unique_ptr<Request> pending;
    unsigned generation = 0;
    bool stopping = false;
    std::atomic<LONG> result{0}, ready{0}, active{0}, frames{0}, effects{0};
    std::thread worker;

public:
    explicit Player(HWND window) : viewport(window), worker([this]{ Run(); }) {}
    ~Player() {
        {
            std::lock_guard lock(mutex);
            pending.reset();
            stopping = true;
        }
        signal.notify_one();
        worker.join();
    }

    int Submit(const Region& region, const uint32_t* before, const uint32_t* after) {
        if (FAILED(result.load()) || !OwnWindow(viewport)) return 0;
        RECT limits = {};
        const size_t count = size_t(region.width)*region.height;
        if (!after || region.width < 16 || region.height < 16 || count > MaxPixels ||
            !GetClientRect(viewport, &limits) || region.x < 0 || region.y < 0 ||
            region.width > limits.right-region.x || region.height > limits.bottom-region.y ||
            !(region.sourceX >= 0 && region.sourceX < region.width &&
              region.sourceY >= 0 && region.sourceY < region.height)) return 0;
        const bool overlay = region.overlay > .5f;
        if (!overlay && (!before || std::memcmp(before,after,count*sizeof(uint32_t)) == 0)) return 0;
        auto request = std::make_unique<Request>();
        request->region = region;
        request->submitted = Clock::now();
        if (!overlay) request->before.assign(before,before+count);
        request->after.assign(after,after+count);
        {
            std::lock_guard lock(mutex);
            pending = std::move(request);
            ++generation;
        }
        signal.notify_one();
        return 1;
    }

    void Stop() {
        {
            std::lock_guard lock(mutex);
            pending.reset();
            ++generation;
        }
        signal.notify_one();
    }

    WaveState State() const { return {result,ready,active,frames,effects}; }

private:
    void Run() noexcept {
        try {
            Renderer renderer;
            result = renderer.Initialize(viewport);
            if (FAILED(result.load())) return;
            ready = 1;
            for (;;) {
                std::unique_lock lock(mutex);
                signal.wait(lock,[&]{ return stopping || bool(pending); });
                if (stopping) return;
                auto request = std::move(pending);
                unsigned id = generation;
                lock.unlock();
                if (Clock::now()-request->submitted > std::chrono::milliseconds(550)) continue;
                Play(renderer, std::move(request), id);
                if (FAILED(result.load())) return;
            }
        } catch (...) {
            result = E_FAIL;
        }
    }

    void Play(Renderer& renderer, std::unique_ptr<Request> request, unsigned id) {
        Renderer::Frames images;
        const Region region = request->region;
        result = renderer.Prepare(*request, images);
        request.reset();
        if (FAILED(result.load())) return;
        const auto start = Clock::now();
        bool visible = false;
        auto nextFrame = start;
        for (;;) {
            {
                std::unique_lock lock(mutex);
                signal.wait_until(lock,nextFrame,[&]{ return stopping || id != generation; });
                if (stopping || id != generation) break;
            }
            if (!IsWindowVisible(viewport)) break;
            const float age = std::chrono::duration<float>(Clock::now()-start).count();
            if (age >= Duration) break;
            renderer.Draw(images,visible ? age : 0.0f);
            const HRESULT displayed = images.swap->Present(0, DXGI_PRESENT_DO_NOT_WAIT);
            result = displayed == DXGI_ERROR_WAS_STILL_DRAWING || SUCCEEDED(displayed) ? S_OK : displayed;
            if (SUCCEEDED(displayed)) {
                ++frames;
                if (!visible) {
                    result = renderer.Show(region, images.swap.Get());
                    if (SUCCEEDED(result.load())) { visible = true; active = 1; ++effects; }
                }
            }
            if (FAILED(result.load())) break;
            nextFrame = std::max(nextFrame+std::chrono::microseconds(16'667),Clock::now());
        }
        renderer.Hide();
        active = 0;
    }
};

API Player* WaveCreate(HWND viewport) {
    if (!OwnWindow(viewport)) return nullptr;
    try { return new Player(viewport); } catch (...) { return nullptr; }
}
API void WaveDestroy(Player* player) { delete player; }
API void WaveCancel(Player* player) { if (player) player->Stop(); }
API int WaveStart(Player* player, const Region* target, const uint32_t* before, const uint32_t* after) {
    if (!player || !target) return 0;
    try { return player->Submit(*target,before,after); } catch (...) { return 0; }
}
API void WaveReadState(Player* player, WaveState* state) {
    if (player && state) *state = player->State();
}
