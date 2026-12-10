import flet as ft
import requests
import subprocess
import os
import time
import threading

# --- HARDWARE DETECTION ---
def get_device_specs():
    ram_mb = 6000
    try:
        with open('/proc/meminfo', 'r') as f:
            for line in f:
                if 'MemTotal' in line:
                    ram_mb = int(line.split()[1]) // 1024
                    break
    except: pass
    cores = os.cpu_count() or 8
    return ram_mb, cores

# --- PRE-DEFINED MODELS (Fixed URLs) ---
# We use /sdcard/Download/llama_models/ because it works on both Termux and APKs
MODEL_DIR = "/sdcard/Download/llama_models"

MODELS = [
    {"name": "Qwen 2.5 3B (Q4)", "url": "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf", "size_mb": 2000, "filename": "qwen-3b.gguf"},
    {"name": "Gemma 2 2B (Q4)", "url": "https://huggingface.co/bartowski/gemma-2-2b-it-GGUF/resolve/main/gemma-2-2b-it-Q4_K_M.gguf", "size_mb": 1600, "filename": "gemma-2b.gguf"},
    {"name": "Llama 3.2 3B (Q4)", "url": "https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_M.gguf", "size_mb": 2000, "filename": "llama-3b.gguf"}
]

def main(page: ft.Page):
    page.title = "LLM Engine"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 10
    page.bgcolor = ft.Colors.BLACK

    ram, cores = get_device_specs()
    
    # Ensure model directory exists
    os.makedirs(MODEL_DIR, exist_ok=True)

    # Shared state
    best_engine = "cpu" 
    active_model_path = ""
    is_picking_file = False # Safety lock for file picker

    # FilePicker Service
    file_picker = ft.FilePicker()

    # ==========================================
    # SERVER SETTINGS CONTROLS
    # ==========================================
    threads_ctrl = ft.TextField(value="4", label="CPU Threads", width=100, keyboard_type=ft.KeyboardType.NUMBER, text_size=12)
    context_ctrl = ft.TextField(value="2048", label="Context Size", width=100, keyboard_type=ft.KeyboardType.NUMBER, text_size=12)
    gpu_layers_ctrl = ft.TextField(value="99", label="GPU Layers", width=100, keyboard_type=ft.KeyboardType.NUMBER, text_size=12)
    temp_ctrl = ft.Slider(min=0.1, max=1.0, value=0.7, label="Temperature: {value}", width=300)

    def auto_optimize_settings(e):
        threads_ctrl.value = "4"
        context_ctrl.value = "4096" if ram > 7000 else "2048"
        gpu_layers_ctrl.value = "99"
        temp_ctrl.value = 0.7
        page.update()

    # ==========================================
    # TAB 1: SYSTEM & BENCHMARK & SETTINGS
    # ==========================================
    bench_status = ft.Text("Ready to benchmark.", color=ft.Colors.GREY_400, size=12)
    bench_progress = ft.ProgressBar(width=300, color=ft.Colors.BLUE)
    
    def run_benchmark(e):
        nonlocal best_engine
        bench_status.value = "Testing CPU only... (Please wait)"
        bench_progress.value = 0.3
        page.update()
        
        if not active_model_path:
            bench_status.value = "Error: Download or Import a model first!"
            bench_status.color = ft.Colors.RED
            page.update()
            return

        # Try Termux path first, then generic path
        cli_path = "/data/data/com.termux/files/home/llama.cpp/build/bin/llama-cli"
        if not os.path.exists(cli_path):
            cli_path = "llama-cli" # Fallback if in PATH

        start_cpu = time.time()
        subprocess.run([cli_path, "-m", active_model_path, "-p", "Hello", "-n", "20", "-t", "4", "-ngl", "0"], 
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cpu_time = time.time() - start_cpu

        bench_progress.value = 0.6
        bench_status.value = f"CPU Time: {cpu_time:.2f}s. Testing GPU..."
        page.update()

        start_gpu = time.time()
        subprocess.run([cli_path, "-m", active_model_path, "-p", "Hello", "-n", "20", "-t", "2", "-ngl", "99"], 
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        gpu_time = time.time() - start_gpu

        bench_progress.value = 1.0
        
        if gpu_time < cpu_time:
            best_engine = "gpu"
            gpu_layers_ctrl.value = "99"
            threads_ctrl.value = "2"
            bench_status.value = f"GPU is FASTER! ({gpu_time:.2f}s vs {cpu_time:.2f}s)."
            bench_status.color = ft.Colors.GREEN
        else:
            best_engine = "cpu"
            gpu_layers_ctrl.value = "0"
            threads_ctrl.value = "4"
            bench_status.value = f"CPU is FASTER! ({cpu_time:.2f}s vs {gpu_time:.2f}s)."
            bench_status.color = ft.Colors.GREEN
        page.update()

    sys_tab = ft.Column([
        ft.Text(f"Device: {ram}MB RAM | {cores} Cores", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.BLUE_400),
        ft.Text("Server Configuration", size=14, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE, margin=ft.Margin(top=10)),
        ft.Row([threads_ctrl, context_ctrl, gpu_layers_ctrl], spacing=10),
        temp_ctrl,
        ft.Row([
            ft.Button(content="Auto-Optimize", on_click=auto_optimize_settings, bgcolor=ft.Colors.ORANGE_700, color=ft.Colors.WHITE),
            ft.Button(content="Run Benchmark", on_click=run_benchmark, bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE),
        ]),
        bench_progress,
        bench_status
    ], scroll=ft.ScrollMode.AUTO, expand=True)

    # ==========================================
    # TAB 2: MODEL MANAGER (WITH IMPORT FIX)
    # ==========================================
    import_status = ft.Text("", size=12, color=ft.Colors.GREEN)

    async def import_model(e):
        nonlocal active_model_path, is_picking_file
        
        # Safety lock to prevent "already_active" crash
        if is_picking_file:
            return
        is_picking_file = True
        
        try:
            result = await file_picker.pick_files(
                allowed_extensions=["gguf"],
                allow_multiple=False
            )
            if result and result.files:
                active_model_path = result.files[0].path
                import_status.value = f"Imported: {os.path.basename(active_model_path)}"
                import_status.color = ft.Colors.GREEN
            else:
                import_status.value = "Import cancelled."
                import_status.color = ft.Colors.RED
        except Exception as ex:
            # Catch the "already_active" error specifically
            if "already_active" in str(ex):
                import_status.value = "Picker busy. Try again in a second."
            else:
                import_status.value = f"Error: {ex}"
            import_status.color = ft.Colors.RED
        finally:
            is_picking_file = False
        page.update()

    def download_model(model_data, progress_bar, status_text):
        nonlocal active_model_path
        filepath = os.path.join(MODEL_DIR, model_data['filename'])
        
        if os.path.exists(filepath):
            status_text.value = "Already downloaded!"
            status_text.color = ft.Colors.GREEN
            active_model_path = filepath
            page.update()
            return

        status_text.value = "Downloading..."
        status_text.color = ft.Colors.BLUE
        page.update()
        
        try:
            # Create directory if it doesn't exist
            os.makedirs(MODEL_DIR, exist_ok=True)
            
            with requests.get(model_data['url'], stream=True) as r:
                r.raise_for_status()
                total = int(r.headers.get('content-length', 0))
                downloaded = 0
                with open(filepath, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            progress_bar.value = downloaded / total
                        page.update()
            
            status_text.value = "Download Complete!"
            status_text.color = ft.Colors.GREEN
            active_model_path = filepath
        except Exception as ex:
            status_text.value = f"Failed: {ex}"
            status_text.color = ft.Colors.RED
        page.update()

    models_list = ft.Column(spacing=15)
    
    # Import Button Section
    models_list.controls.append(
        ft.Container(
            content=ft.Column([
                ft.Text("Import Local Model", weight=ft.FontWeight.BOLD, size=14, color=ft.Colors.WHITE),
                ft.Row([
                    ft.Button(content="Select .gguf File", on_click=import_model, bgcolor=ft.Colors.PURPLE_700, color=ft.Colors.WHITE, icon=ft.Icons.FOLDER_OPEN),
                    import_status
                ])
            ]),
            bgcolor=ft.Colors.GREY_900,
            border_radius=10,
            padding=15,
            border=ft.Border.all(1, ft.Colors.PURPLE_700)
        )
    )

    for m in MODELS:
        fits_ram = "✅ Fits" if m['size_mb'] < (ram - 2000) else "❌ Too Big"
        fits_color = ft.Colors.GREEN if m['size_mb'] < (ram - 2000) else ft.Colors.RED
        
        prog = ft.ProgressBar(width=200, visible=False)
        stat = ft.Text("", size=11)
        
        def make_dl_func(data, p, s):
            return lambda e: threading.Thread(target=download_model, args=(data, p, s)).start()

        models_list.controls.append(
            ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(m['name'], weight=ft.FontWeight.BOLD, size=14, expand=True),
                        ft.Text(fits_ram, color=fits_color, size=12),
                        ft.Text(f"~{m['size_mb']}MB", color=ft.Colors.GREY_400, size=12)
                    ]),
                    ft.Row([
                        ft.Button(content="Download", on_click=make_dl_func(m, prog, stat), bgcolor=ft.Colors.BLUE_800, color=ft.Colors.WHITE, width=120),
                        prog
                    ]),
                    stat
                ]),
                bgcolor=ft.Colors.BLUE_GREY_900,
                border_radius=10,
                padding=15
            )
        )

    models_tab = ft.Column([
        ft.Text("Model Manager", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.BLUE_400),
        ft.Text(f"Available RAM: ~{ram - 2000}MB", size=12, color=ft.Colors.GREY_400),
        models_list
    ], scroll=ft.ScrollMode.AUTO, expand=True)

    # ==========================================
    # TAB 3: CHAT
    # ==========================================
    chat_history = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=10)
    user_input = ft.TextField(hint_text="Type your message...", expand=True, border_color=ft.Colors.BLUE_400, color=ft.Colors.WHITE, bgcolor=ft.Colors.BLUE_GREY_900, text_size=14)
    server_status = ft.Text("Server: Offline", color=ft.Colors.RED, size=12)
    server_process = None

    def start_server(e):
        nonlocal server_process
        if not active_model_path:
            server_status.value = "Error: Download or Import a model first!"
            server_status.color = ft.Colors.RED
            page.update()
            return

        if server_process:
            server_process.terminate()
            time.sleep(1)
        
        # Try Termux path, fallback to generic
        server_bin = "/data/data/com.termux/files/home/llama.cpp/build/bin/llama-server"
        if not os.path.exists(server_bin):
            server_bin = "llama-server"

        cmd = [
            server_bin,
            "-m", active_model_path, 
            "-c", context_ctrl.value, 
            "-t", threads_ctrl.value, 
            "-ngl", gpu_layers_ctrl.value,
            "--temp", temp_ctrl.value,
            "-fa", "--jinja", "--host", "0.0.0.0", "--port", "8080"
        ]
        try:
            server_process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            server_status.value = f"Server: ONLINE (Port 8080)"
            server_status.color = ft.Colors.GREEN
        except Exception as ex:
            server_status.value = f"Error: {ex}"
        page.update()

    def send_msg(e):
        if not user_input.value: return
        chat_history.controls.append(ft.Container(content=ft.Text(f"You: {user_input.value}", color=ft.Colors.WHITE, size=14), bgcolor=ft.Colors.BLUE_800, border_radius=12, padding=12, alignment=ft.Alignment.CENTER_RIGHT))
        loading = ft.Container(content=ft.Text("Thinking...", color=ft.Colors.GREEN_400, italic=True, size=12), padding=12)
        chat_history.controls.append(loading)
        page.update()

        try:
            res = requests.post("http://localhost:8080/v1/chat/completions", json={"messages": [{"role": "user", "content": user_input.value}], "temperature": float(temp_ctrl.value), "max_tokens": 512}, timeout=120)
            reply = res.json()['choices'][0]['message']['content']
        except Exception as err:
            reply = f"Error: Is server started? ({err})"

        chat_history.controls.remove(loading)
        chat_history.controls.append(ft.Container(content=ft.Text(f"AI: {reply}", color=ft.Colors.WHITE, size=14), bgcolor=ft.Colors.GREY_800, border_radius=12, padding=12, alignment=ft.Alignment.CENTER_LEFT))
        user_input.value = ""
        page.update()

    user_input.on_submit = send_msg

    chat_tab = ft.Column([
        ft.Row([ft.Text("Chat", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.BLUE_400, expand=True), server_status]),
        ft.Button(content="Start/Restart Server", on_click=start_server, bgcolor=ft.Colors.GREEN_700, color=ft.Colors.WHITE, width=200),
        chat_history,
        ft.Row([user_input, ft.Button(content="Send", on_click=send_msg, color=ft.Colors.WHITE, bgcolor=ft.Colors.BLUE_600)])
    ], expand=True)

    # ==========================================
    # MAIN LAYOUT
    # ==========================================
    page.add(
        ft.Tabs(
            length=3,
            content=ft.Column(
                expand=True,
                controls=[
                    ft.TabBar(tabs=[
                        ft.Tab(label="System & Settings", icon=ft.Icons.SETTINGS),
                        ft.Tab(label="Model Manager", icon=ft.Icons.DOWNLOAD),
                        ft.Tab(label="Chat", icon=ft.Icons.CHAT),
                    ]),
                    ft.TabBarView(
                        expand=True,
                        controls=[sys_tab, models_tab, chat_tab],
                    ),
                ],
            ),
            expand=True
        )
    )

ft.run(main)
