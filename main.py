import flet as ft
import subprocess
import os
import json
import time
import threading

UBUNTU = "ubuntu"
TOOLS_PKGS = "wget curl git build-essential cmake python3 python3-pip nodejs npm"

def run_ub(cmd, timeout=120):
    try:
        r = subprocess.run(['proot-distro','login',UBUNTU,'--','bash','-c',cmd],
                           capture_output=True, text=True, timeout=timeout)
        return (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return "Error: command timed out."
    except Exception as e:
        return f"Error: {e}"

def ubuntu_installed():
    try:
        return UBUNTU in subprocess.run(['proot-distro','list'],capture_output=True,text=True).stdout
    except:
        return False

def main(page: ft.Page):
    page.title = "LLM Engine Harness"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 8
    page.bgcolor = ft.Colors.BLACK

    # ---------- STATE ----------
    current_project = ""   # ubuntu home path e.g. /root/projects/website
    active_model = ""
    server_proc = None
    best_engine = "cpu"

    # ---------- PREFERENCES ----------
    threads_ctrl = ft.TextField(value="4", label="CPU Threads", width=110, keyboard_type=ft.KeyboardType.NUMBER, text_size=12)
    context_ctrl = ft.TextField(value="2048", label="Context", width=110, keyboard_type=ft.KeyboardType.NUMBER, text_size=12)
    gpu_ctrl = ft.TextField(value="99", label="GPU Layers", width=110, keyboard_type=ft.KeyboardType.NUMBER, text_size=12)
    temp_ctrl = ft.Slider(min=0.1, max=1.0, value=0.7, label="Temp: {value}", width=300)
    port_ctrl = ft.TextField(value="8080", label="LLM Port", width=110, keyboard_type=ft.KeyboardType.NUMBER, text_size=12)

    def auto_opt(e):
        threads_ctrl.value="4"; context_ctrl.value="2048"; gpu_ctrl.value="99"; temp_ctrl.value=0.7
        page.update()

    # ---------- TAB: BENCHMARK ----------
    bench_status = ft.Text("Ready.", color=ft.Colors.GREY_400, size=12)
    bench_prog = ft.ProgressBar(width=300, color=ft.Colors.ORANGE)
    def run_bench(e):
        nonlocal best_engine
        if not active_model:
            bench_status.value="Load a model in Models tab first!"; bench_status.color=ft.Colors.RED; page.update(); return
        bench_status.value="Testing CPU..."; bench_prog.value=0.3; page.update()
        t=time.time(); run_ub(f'cd ~ && llama-cli -m {active_model} -p "hi" -n 20 -t 4 -ngl 0 2>/dev/null'); cpu=time.time()-t
        bench_status.value=f"CPU {cpu:.1f}s | testing GPU..."; bench_prog.value=0.7; page.update()
        t=time.time(); run_ub(f'cd ~ && llama-cli -m {active_model} -p "hi" -n 20 -t 2 -ngl 99 2>/dev/null'); gpu=time.time()-t
        if gpu<cpu: best_engine="gpu"; gpu_ctrl.value="99"; threads_ctrl.value="2"; msg=f"GPU WINS ({gpu:.1f}s vs {cpu:.1f}s)"
        else: best_engine="cpu"; gpu_ctrl.value="0"; threads_ctrl.value="4"; msg=f"CPU WINS ({cpu:.1f}s vs {gpu:.1f}s)"
        bench_prog.value=1.0; bench_status.value=msg; bench_status.color=ft.Colors.GREEN; page.update()
    bench_tab = ft.Column([
        ft.Text("Benchmark", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.ORANGE_400),
        ft.Text("Tests CPU vs Mali-GPU to pick the fastest engine.", size=12, color=ft.Colors.GREY_400),
        ft.Button(content="Run Auto-Benchmark", on_click=run_bench, bgcolor=ft.Colors.ORANGE_700, color=ft.Colors.WHITE, width=260),
        bench_prog, bench_status
    ], scroll=ft.ScrollMode.AUTO, expand=True)

    # ---------- TAB: SERVER ----------
    srv_status = ft.Text("Server: Offline", color=ft.Colors.RED, size=12)
    def get_ip():
        import socket
        try:
            s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.connect(("8.8.8.8",80)); ip=s.getsockname()[0]; s.close(); return ip
        except: return "127.0.0.1"
    ip_text = ft.Text(f"IP: {get_ip()}", size=13, color=ft.Colors.GREEN)
    def start_srv(e):
        nonlocal server_proc
        if not active_model:
            srv_status.value="Load a model first!"; srv_status.color=ft.Colors.RED; page.update(); return
        if server_proc:
            run_ub("pkill -f llama-server 2>/dev/null"); time.sleep(1)
        ngl = gpu_ctrl.value if best_engine=="gpu" else "0"
        th = threads_ctrl.value
        cmd = (f'nohup llama-server -m {active_model} -c {context_ctrl.value} -t {th} -ngl {ngl} '
               f'-fa --jinja --host 0.0.0.0 --port {port_ctrl.value} > /tmp/llm.log 2>&1 & echo $!')
        pid = run_ub(cmd)
        srv_status.value=f"Server ONLINE (pid {pid}) port {port_ctrl.value}" if pid.strip().isdigit() else f"Status: {pid[:60]}"
        srv_status.color=ft.Colors.GREEN; page.update()
    def stop_srv(e):
        run_ub("pkill -f llama-server 2>/dev/null"); srv_status.value="Server: Offline"; srv_status.color=ft.Colors.RED; page.update()
    def show_logs(e):
        logs_text.value = run_ub("tail -n 40 /tmp/llm.log") or "(no logs)"; page.update()
    logs_text = ft.TextField(value="", multiline=True, read_only=True, bgcolor=ft.Colors.BLACK, color=ft.Colors.GREY_400, text_size=11, min_lines=8, max_lines=12)
    server_tab = ft.Column([
        ft.Text("LLM Server", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.ORANGE_400),
        ip_text, srv_status,
        ft.Row([port_ctrl, threads_ctrl, context_ctrl, gpu_ctrl], spacing=8, wrap=True),
        ft.Row([
            ft.Button(content="Start", on_click=start_srv, bgcolor=ft.Colors.GREEN_700, color=ft.Colors.WHITE),
            ft.Button(content="Stop", on_click=stop_srv, bgcolor=ft.Colors.RED_700, color=ft.Colors.WHITE),
            ft.Button(content="Logs", on_click=show_logs, bgcolor=ft.Colors.GREY_700, color=ft.Colors.WHITE),
        ]),
        ft.Text("Connect from PC:", size=12, color=ft.Colors.GREY_400),
        ft.Container(content=ft.Text(f"export OPENAI_BASE_URL=http://{get_ip()}:{port_ctrl.value}/v1", color=ft.Colors.WHITE, size=11),
                     bgcolor=ft.Colors.GREY_900, padding=10, border_radius=6),
        logs_text
    ], scroll=ft.ScrollMode.AUTO, expand=True)

    # ---------- TAB: MODELS & PREFS ----------
    import_status = ft.Text("", size=12, color=ft.Colors.GREEN)
    def on_pick(e):
        nonlocal active_model
        if e.files:
            active_model = e.files[0].path
            import_status.value=f"Loaded: {os.path.basename(active_model)}"; import_status.color=ft.Colors.GREEN
        page.update()
    file_picker = ft.FilePicker(on_result=on_pick)
    def trigger_pick(e): file_picker.pick_files(allowed_extensions=["gguf"], allow_multiple=False)
    def auto_scan(e):
        nonlocal active_model
        found = run_ub("ls ~/llama.cpp/*.gguf /sdcard/Download/llama_models/*.gguf 2>/dev/null | head -n1")
        if found and ".gguf" in found:
            active_model=found; import_status.value=f"Auto-found: {os.path.basename(found)}"; import_status.color=ft.Colors.GREEN
        else: import_status.value="No .gguf found. Download or import one."; import_status.color=ft.Colors.RED
        page.update()
    models_tab = ft.Column([
        ft.Text("Models & Preferences", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.ORANGE_400),
        ft.Text("Model", size=14, weight=ft.FontWeight.BOLD),
        ft.Row([
            ft.Button(content="Import .gguf", on_click=trigger_pick, bgcolor=ft.Colors.PURPLE_700, color=ft.Colors.WHITE, icon=ft.Icons.FOLDER_OPEN),
            ft.Button(content="Auto-Scan", on_click=auto_scan, bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE),
        ]),
        import_status,
        ft.Divider(),
        ft.Text("Preferences", size=14, weight=ft.FontWeight.BOLD),
        ft.Row([threads_ctrl, context_ctrl, gpu_ctrl], spacing=8, wrap=True),
        temp_ctrl,
        ft.Button(content="Auto-Optimize", on_click=auto_opt, bgcolor=ft.Colors.ORANGE_700, color=ft.Colors.WHITE, width=220)
    ], scroll=ft.ScrollMode.AUTO, expand=True)

    # ---------- TAB: TERMINAL ----------
    term_out = ft.TextField(value="root@ubuntu:~# \n", multiline=True, read_only=True, bgcolor=ft.Colors.BLACK,
                            color=ft.Colors.GREEN_400, text_size=12, min_lines=22, max_lines=22)
    term_in = ft.TextField(label="Bash command", expand=True, bgcolor=ft.Colors.GREY_900, color=ft.Colors.WHITE, text_size=13)
    def run_term(e):
        c=term_in.value
        if not c: return
        term_out.value += f"$ {c}\n" + (run_ub(c) or "") + "\n"
        term_in.value=""; page.update()
    term_in.on_submit = run_term
    terminal_tab = ft.Column([
        ft.Text("Ubuntu Terminal", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.ORANGE_400),
        ft.Row([term_in, ft.Button(content="Run", on_click=run_term, bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE)]),
        term_out
    ], expand=True)

    # ---------- TAB: PROJECTS (folders + agent chat + live view) ----------
    proj_input = ft.TextField(label="New project name (e.g. website)", expand=True, bgcolor=ft.Colors.GREY_900, color=ft.Colors.WHITE)
    proj_list = ft.Column(spacing=8)
    proj_label = ft.Text("No project selected", size=12, color=ft.Colors.GREY_400)

    def refresh_projects():
        proj_list.controls.clear()
        raw = run_ub("ls -1 ~/projects 2>/dev/null")
        for name in raw.splitlines():
            if not name.strip(): continue
            proj_list.controls.append(ft.Row([
                ft.Icon(ft.Icons.FOLDER, color=ft.Colors.ORANGE_400),
                ft.Text(name, expand=True, color=ft.Colors.WHITE),
                ft.Button(content="Open", on_click=lambda e,n=name: open_project(n), bgcolor=ft.Colors.BLUE_800, color=ft.Colors.WHITE, width=90)
            ]))
        if not proj_list.controls:
            proj_list.controls.append(ft.Text("No projects yet. Create one above.", color=ft.Colors.GREY_500))
        page.update()

    def create_project(e):
        name = proj_input.value.strip().replace(" ","_")
        if not name: return
        run_ub(f'mkdir -p ~/projects/{name}')
        proj_input.value=""; open_project(name); refresh_projects()

    def open_project(name):
        nonlocal current_project
        current_project = f"/root/projects/{name}"
        proj_label.value = f"Active project: ~/projects/{name}"
        proj_label.color = ft.Colors.GREEN
        page.update()

    # agent chat
    chat = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=8)
    chat_in = ft.TextField(hint_text="Tell the model what to build in this project...", expand=True, bgcolor=ft.Colors.GREY_900, color=ft.Colors.WHITE)

    TOOLS = [{
        "type":"function","function":{"name":"execute_command",
        "description":"Run a bash command inside the current project folder on Ubuntu. Use to write files, install deps, run code.",
        "parameters":{"type":"object","properties":{"command":{"type":"string"}},"required":["command"]}}},
        {"type":"function","function":{"name":"run_web_ui",
        "description":"Call this when a local web server is running so the user can preview it. Provide the port number.",
        "parameters":{"type":"object","properties":{"port":{"type":"integer"}},"required":["port"]}}}]

    def ask_run_ui(port):
        def yes(e):
            close_dlg()
            webview.url = f"http://localhost:{port}"
            tabs.selected_index = 5  # live view tab
            page.update()
        def no(e): close_dlg()
        def close_dlg(e=None):
            page.overlay[:] = [d for d in page.overlay if d is not file_picker]
            page.update()
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Run Web UI?"),
            content=ft.Text(f"The model wants to open the live preview on port {port}."),
            actions=[ft.Button("Open Live View", on_click=yes, bgcolor=ft.Colors.GREEN_700, color=ft.Colors.WHITE),
                     ft.Button("Cancel", on_click=no)],
            actions_alignment=ft.MainAxisAlignment.END)
        page.overlay.append(dlg); page.update()
        # need to call open_dialog; store ref
        nonlocal _dlg_ref; _dlg_ref = dlg
        page.show_dialog(dlg)
    _dlg_ref = None

    def agent_loop(user_msg):
        nonlocal current_project
        if not active_model:
            chat.controls.append(ft.Text("Load a model first in Models tab!", color=ft.Colors.RED)); page.update(); return
        if not current_project:
            chat.controls.append(ft.Text("Open a project first!", color=ft.Colors.RED)); page.update(); return
        messages=[{"role":"user","content":user_msg}]
        for _ in range(6):
            try:
                res = requests.post(f"http://localhost:{port_ctrl.value}/v1/chat/completions",
                    json={"messages":messages,"tools":TOOLS,"tool_choice":"auto","temperature":float(temp_ctrl.value),"max_tokens":1024}, timeout=180)
                data=res.json()['choices'][0]['message']
            except Exception as ex:
                chat.controls.append(ft.Text(f"Server error: {ex}", color=ft.Colors.RED)); page.update(); return
            tc = data.get("tool_calls")
            if tc:
                messages.append(data)
                for call in tc:
                    fn = call['function']['name']; args=json.loads(call['function']['arguments'])
                    if fn=="execute_command":
                        out = run_ub(f'cd {current_project} && {args["command"]}', timeout=120)
                        chat.controls.append(ft.Container(content=ft.Text(f"$ {args['command']}\n{out[:500]}", color=ft.Colors.CYAN_200, size=11),
                                       bgcolor=ft.Colors.GREY_900, border_radius=8, padding=10)); page.update()
                        messages.append({"role":"tool","tool_call_id":call['id'],"content":out[:2000]})
                    elif fn=="run_web_ui":
                        ask_run_ui(args.get("port",3000)); return
            else:
                chat.controls.append(ft.Container(content=ft.Text(data.get("content",""), color=ft.Colors.WHITE, size=13),
                               bgcolor=ft.Colors.GREY_800, border_radius=12, padding=12)); page.update(); return
        chat.controls.append(ft.Text("(stopped after 6 tool steps)", color=ft.Colors.GREY_400)); page.update()

    def send_agent(e):
        if not chat_in.value: return
        chat.controls.append(ft.Container(content=ft.Text(f"You: {chat_in.value}", color=ft.Colors.WHITE, size=13),
                       bgcolor=ft.Colors.BLUE_800, border_radius=12, padding=12, alignment=ft.Alignment.CENTER_RIGHT)); page.update()
        msg=chat_in.value; chat_in.value=""
        page.run_thread(agent_loop, msg)
    chat_in.on_submit = send_agent

    # live view webview
    webview = ft.WebView(url="about:blank", expand=True)
    live_bar = ft.Row([ft.TextField(label="Preview URL", value="http://localhost:3000", expand=True, bgcolor=ft.Colors.GREY_900, color=ft.Colors.WHITE, text_size=12),
                       ft.Button(content="Load", on_click=lambda e: (setattr(webview,'url',live_url.value), page.update()), bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE)])
    live_url = live_bar.controls[0]

    projects_tab = ft.Column([
        ft.Text("Projects", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.ORANGE_400),
        ft.Row([proj_input, ft.Button(content="Create", on_click=create_project, bgcolor=ft.Colors.GREEN_700, color=ft.Colors.WHITE)]),
        proj_label, proj_list,
        ft.Divider(),
        chat,
        ft.Row([chat_in, ft.Button(content="Build", on_click=send_agent, bgcolor=ft.Colors.BLUE_600, color=ft.Colors.WHITE)])
    ], scroll=ft.ScrollMode.AUTO, expand=True)

    live_tab = ft.Column([live_bar, webview], expand=True)

    # ---------- FIRST-LAUNCH SETUP ----------
    setup_status = ft.Text("Detecting environment...", size=14, color=ft.Colors.GREY_400)
    setup_prog = ft.ProgressBar(visible=True, width=300, color=ft.Colors.ORANGE)
    def do_setup(e):
        setup_status.value="Installing Ubuntu (proot-distro)..."; setup_prog.value=0.2; page.update()
        run_ub("echo ok")  # ensure exists; if not installed this errors, handle below
        if not ubuntu_installed():
            setup_status.value="Downloading Ubuntu rootfs..."; page.update()
            subprocess.run(['proot-distro','install',UBUNTU,'--yes'], capture_output=True, text=True, timeout=600)
        setup_status.value="Installing tools (wget, nodejs, python, cmake)..."; setup_prog.value=0.6; page.update()
        run_ub(f"apt update && apt install -y {TOOLS_PKGS}", timeout=600)
        setup_prog.value=1.0; setup_status.value="Ready! Tap Continue."; setup_status.color=ft.Colors.GREEN; page.update()
    setup_tab = ft.Column([
        ft.Text("Welcome to LLM Engine Harness", size=22, weight=ft.FontWeight.BOLD, color=ft.Colors.ORANGE_400),
        ft.Text("This app runs a full Ubuntu environment on your phone to host your AI, build websites/games, and preview them live.", size=13, color=ft.Colors.GREY_300),
        setup_status, setup_prog,
        ft.Button(content="Initialize Ubuntu", on_click=do_setup, bgcolor=ft.Colors.ORANGE_700, color=ft.Colors.WHITE, width=260),
        ft.Button(content="Continue to App", on_click=lambda e: (setattr(tabs,'selected_index',1), page.update()), bgcolor=ft.Colors.GREEN_700, color=ft.Colors.WHITE, width=260)
    ], scroll=ft.ScrollMode.AUTO, expand=True)

    # ---------- MAIN TABS ----------
    tabs = ft.Tabs(length=6, content=ft.Column(expand=True, controls=[
        ft.TabBar(tabs=[
            ft.Tab(label="Setup", icon=ft.Icons.INSTALL_DESKTOP),
            ft.Tab(label="Benchmark", icon=ft.Icons.SPEED),
            ft.Tab(label="Server", icon=ft.Icons.DNS),
            ft.Tab(label="Models", icon=ft.Icons.CLOUD_DOWNLOAD),
            ft.Tab(label="Terminal", icon=ft.Icons.TERMINAL),
            ft.Tab(label="Projects", icon=ft.Icons.FOLDER),
            ft.Tab(label="Live View", icon=ft.Icons.VISIBILITY),
        ]),
        ft.TabBarView(expand=True, controls=[setup_tab, bench_tab, server_tab, models_tab, terminal_tab, projects_tab, live_tab]),
    ]), expand=True)

    page.overlay.append(file_picker)
    page.add(tabs)
    refresh_projects()

ft.run(main)
