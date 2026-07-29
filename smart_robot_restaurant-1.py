import threading
import time
import cv2
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
import numpy as np

# ---------------------------------------------------------------------------
# Voice engine (optional)
# ---------------------------------------------------------------------------
try:
    import pyttsx3
    VOICE_ENGINE = pyttsx3.init()
    SPEAKING = False
except ImportError:
    print("[Voice] pyttsx3 not installed. Voice output will be disabled.")
    VOICE_ENGINE = None
    SPEAKING = False
except Exception as e:
    print(f"[Voice] Error initializing pyttsx3: {e}. Voice output disabled.")
    VOICE_ENGINE = None
    SPEAKING = False

_speaking_lock = threading.Lock()


def speak_welcome(text):
    global SPEAKING
    if not VOICE_ENGINE:
        return
    with _speaking_lock:
        if SPEAKING:
            return
        SPEAKING = True
    try:
        print(f"[Voice] Speaking: {text}")
        VOICE_ENGINE.say(text)
        VOICE_ENGINE.runAndWait()
    finally:
        with _speaking_lock:
            SPEAKING = False


# ---------------------------------------------------------------------------
# Colors / theme
# ---------------------------------------------------------------------------
COLOR_PRIMARY = "#007966"
COLOR_SECONDARY = "#004d40"
COLOR_ACCENT = "#ff9800"
COLOR_BACKGROUND = "#f0f0f0"
COLOR_FRAME_BG = "#ffffff"
COLOR_SUCCESS = "#4caf50"
COLOR_DANGER = "#f44336"
COLOR_INFO = "#2196f3"
COLOR_WARNING = "#ffeb3b"

# ---------------------------------------------------------------------------
# GPIO (falls back to a mock implementation off-device)
# ---------------------------------------------------------------------------
try:
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
except ImportError:
    class GPIO:
        BCM = OUT = IN = HIGH = LOW = 1

        @staticmethod
        def setwarnings(flag):
            pass

        @staticmethod
        def setmode(mode):
            pass

        @staticmethod
        def setup(pins, mode=None):
            pass

        @staticmethod
        def output(pins, state=None):
            pass

        @staticmethod
        def PWM(pin, freq):
            class DummyPWM:
                def __init__(self, pin=None, freq=None):
                    pass

                def start(self, dc):
                    print(f"[Mock PWM] Pin {pin} started with DC {dc}")

                def ChangeDutyCycle(self, dc):
                    print(f"[Mock PWM] Pin {pin} changed DC to {dc}")

                def stop(self):
                    print(f"[Mock PWM] Pin {pin} stopped")

            return DummyPWM()

        @staticmethod
        def cleanup():
            pass

IN1, IN2, IN3, IN4, ENA, ENB = 17, 27, 22, 23, 24, 25
TRIG, ECHO = 5, 6

pwmA = None
pwmB = None


def setup_gpio():
    global pwmA, pwmB
    try:
        GPIO.setup([IN1, IN2, IN3, IN4, ENA, ENB], GPIO.OUT)
        GPIO.output([IN1, IN2, IN3, IN4], GPIO.LOW)
        GPIO.setup(TRIG, GPIO.OUT)
        GPIO.setup(ECHO, GPIO.IN)
        GPIO.output(TRIG, GPIO.LOW)
        pwmA = GPIO.PWM(ENA, 100)
        pwmB = GPIO.PWM(ENB, 100)
        pwmA.start(0)
        pwmB.start(0)
        print("[GPIO] Pins and PWM initialized on RPi.")
    except AttributeError:
        print("[GPIO] Using Mock GPIO/PWM.")

        class DummyPWM:
            def __init__(self, pin=None, freq=None):
                pass

            def start(self, dc):
                pass

            def ChangeDutyCycle(self, dc):
                pass

            def stop(self):
                pass

        pwmA = DummyPWM()
        pwmB = DummyPWM()


setup_gpio()

# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------
manual_speed = 100
line_speed = 100
route = []
recording = False
running = True
cap = None
latest_frame = [None]
frame_lock = threading.Lock()

user_name = "Guest"
table_number = 1
orders = []

control_mode = "MANUAL"
color_to_follow = "RED"

OBSTACLE_DISTANCE_THRESHOLD = 20
OBSTACLE_DETECTED = False

COLOR_RANGES = {
    "RED": ([0, 100, 100], [10, 255, 255]),
    "GREEN": ([35, 100, 100], [85, 255, 255]),
    "BLUE": ([100, 100, 100], [130, 255, 255]),
    "YELLOW": ([20, 100, 100], [35, 255, 255]),
    "CYAN": ([85, 100, 100], [100, 255, 255]),
}

menu_items = [
    {"id": 1, "name": "Hyderabadi Chicken Biryani", "price": 220},
    {"id": 2, "name": "Chicken 65", "price": 260},
    {"id": 3, "name": "Boneless Chicken Biryani", "price": 250},
    {"id": 4, "name": "Tandoori Chicken Biryani", "price": 270},
    {"id": 5, "name": "Andhra Chicken Biryani", "price": 230},
    {"id": 6, "name": "Malabar Chicken Biryani", "price": 240},
    {"id": 7, "name": "Ambur Chicken Biryani", "price": 230},
    {"id": 8, "name": "Thalassery Chicken Biryani", "price": 240},
    {"id": 9, "name": "Mughlai Chicken Biryani", "price": 250},
    {"id": 10, "name": "Butter Chicken Biryani", "price": 280},
]


# ---------------------------------------------------------------------------
# Motor control
# ---------------------------------------------------------------------------
def forward(speed=None):
    s = speed if speed else line_speed
    try:
        GPIO.output(IN1, GPIO.HIGH)
        GPIO.output(IN2, GPIO.LOW)
        GPIO.output(IN3, GPIO.HIGH)
        GPIO.output(IN4, GPIO.LOW)
        pwmA.ChangeDutyCycle(s)
        pwmB.ChangeDutyCycle(s)
    except AttributeError:
        pass


def backward(speed=None):
    s = speed if speed else line_speed
    try:
        GPIO.output(IN1, GPIO.LOW)
        GPIO.output(IN2, GPIO.HIGH)
        GPIO.output(IN3, GPIO.LOW)
        GPIO.output(IN4, GPIO.HIGH)
        pwmA.ChangeDutyCycle(s)
        pwmB.ChangeDutyCycle(s)
    except AttributeError:
        pass


def left(speed=None):
    s = speed if speed else line_speed
    try:
        GPIO.output(IN1, GPIO.LOW)
        GPIO.output(IN2, GPIO.HIGH)
        GPIO.output(IN3, GPIO.HIGH)
        GPIO.output(IN4, GPIO.LOW)
        pwmA.ChangeDutyCycle(s)
        pwmB.ChangeDutyCycle(s)
    except AttributeError:
        pass


def right(speed=None):
    s = speed if speed else line_speed
    try:
        GPIO.output(IN1, GPIO.HIGH)
        GPIO.output(IN2, GPIO.LOW)
        GPIO.output(IN3, GPIO.LOW)
        GPIO.output(IN4, GPIO.HIGH)
        pwmA.ChangeDutyCycle(s)
        pwmB.ChangeDutyCycle(s)
    except AttributeError:
        pass


def stop():
    try:
        GPIO.output([IN1, IN2, IN3, IN4], GPIO.LOW)
        pwmA.ChangeDutyCycle(0)
        pwmB.ChangeDutyCycle(0)
    except AttributeError:
        pass


# ---------------------------------------------------------------------------
# Ultrasonic distance (mock: returns 15.0 periodically to simulate an obstacle)
# ---------------------------------------------------------------------------
_distance_counter = {"n": 0}

# True only when running on real hardware with a live GPIO module (not the mock).
_ON_REAL_HARDWARE = hasattr(GPIO, "add_event_detect")


def get_distance():
    if _ON_REAL_HARDWARE:
        # Placeholder for a real HC-SR04 ultrasonic read (trigger pulse + echo timing).
        # Replace this with actual sensor code when running on the Pi.
        return 100.0

    # Off real hardware: simulate an obstacle appearing periodically so the
    # AUTO-mode obstacle-avoidance path is actually exercisable during testing.
    _distance_counter["n"] += 1
    if _distance_counter["n"] % 20 == 0:
        return 15.0
    return 100.0


# ---------------------------------------------------------------------------
# Route recording / playback
# ---------------------------------------------------------------------------
def record_move(move):
    global route
    if recording:
        route.append(move)


def save_route():
    try:
        with open(f"route_T{table_number}.txt", "w") as f:
            f.write(",".join(route))
        update_status(f"Route saved for Table {table_number}.", status_type="success")
    except Exception as e:
        update_status(f"Error saving route: {e}", status_type="danger")


def load_route():
    try:
        with open(f"route_T{table_number}.txt", "r") as f:
            content = f.read().strip()
        if not content:
            return []
        return content.split(",")
    except FileNotFoundError:
        return route.copy()


def invert_route(r):
    opp = {"F": "B", "B": "F", "L": "R", "R": "L"}
    return [opp.get(m, "F") for m in reversed(r)]


def play_route(r):
    if control_mode == "AUTO":
        update_status("Cannot play route while in AUTO mode.", status_type="warning")
        return
    if not r:
        update_status("No route recorded yet.", status_type="warning")
        return
    update_status("Playing recorded route...", status_type="info")
    for move in r:
        if not running:
            break
        if move == "F":
            forward()
        elif move == "B":
            backward()
        elif move == "L":
            left()
        elif move == "R":
            right()
        time.sleep(0.5)
    stop()
    update_status("Route play finished.", status_type="success")


def return_to_base():
    if control_mode == "AUTO":
        update_status("Cannot return to base while in AUTO mode.", status_type="warning")
        return
    update_status("Returning to base...", status_type="info")
    threading.Thread(target=play_route, args=(invert_route(load_route()),), daemon=True).start()


# ---------------------------------------------------------------------------
# Color line following
# ---------------------------------------------------------------------------
def color_line_follow():
    global OBSTACLE_DETECTED

    if control_mode != "AUTO":
        return

    distance = get_distance()
    if distance < OBSTACLE_DISTANCE_THRESHOLD:
        stop()
        OBSTACLE_DETECTED = True
        update_status(f"OBSTACLE DETECTED! Distance: {distance:.1f} cm. Robot Stopped.",
                      status_type="danger")
        return

    OBSTACLE_DETECTED = False

    with frame_lock:
        frame = latest_frame[0]

    if frame is None:
        stop()
        return

    hsv = cv2.cvtColor(frame, cv2.COLOR_RGB2HSV)
    lower_bound, upper_bound = COLOR_RANGES.get(color_to_follow, COLOR_RANGES["RED"])
    mask = cv2.inRange(hsv, np.array(lower_bound), np.array(upper_bound))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    if contours:
        largest_contour = max(contours, key=cv2.contourArea)
        M = cv2.moments(largest_contour)
        if M["m00"] > 100:
            cX = int(M["m10"] / M["m00"])
            frame_center = frame.shape[1] // 2
            tolerance = 30

            if cX < frame_center - tolerance:
                left(line_speed)
            elif cX > frame_center + tolerance:
                right(line_speed)
            else:
                forward(line_speed)

            update_status(f"AUTO Mode. Following {color_to_follow} line.", status_type="success")
        else:
            stop()
            update_status("AUTO Mode. Line lost/too small. Robot Stopped.", status_type="warning")
    else:
        stop()
        update_status(f"AUTO Mode. No {color_to_follow} line detected. Robot Stopped.",
                      status_type="warning")


def line_follow_loop():
    while running:
        if control_mode == "AUTO":
            color_line_follow()
        time.sleep(0.05)


# ---------------------------------------------------------------------------
# UI callbacks
# ---------------------------------------------------------------------------
def toggle_control_mode():
    global control_mode
    if control_mode == "MANUAL":
        control_mode = "AUTO"
        update_status(f"Control set to AUTO. Following {color_to_follow} line for Table {table_number}.",
                      status_type="danger")
        toggle_button.config(text="Switch to MANUAL (CV2 Line Follower)", bg=COLOR_DANGER,
                              activebackground="#c43e30")
    else:
        control_mode = "MANUAL"
        stop()
        update_status("Control set to MANUAL.", status_type="success")
        toggle_button.config(text="Switch to AUTO (CV2 Line Follower)", bg=COLOR_SUCCESS,
                              activebackground="#3e8e41")

    for btn in manual_control_buttons:
        state = "disabled" if control_mode == "AUTO" else "normal"
        btn.config(state=state)


def update_color_choice():
    global color_to_follow
    new_color = color_var.get()
    if new_color in COLOR_RANGES:
        color_to_follow = new_color
        if control_mode == "AUTO":
            update_status(f"Control set to AUTO. Following {color_to_follow} line.", status_type="info")


def update_table_choice():
    global table_number
    try:
        new_table = int(table_var.get())
        if 1 <= new_table <= 10:
            table_number = new_table
            table_number_label.config(text=f"Current Target: Table {table_number}")
            update_status(f"Target Table {table_number} set for route mapping/playback.", status_type="info")
    except ValueError:
        pass


def update_status(message, status_type="info"):
    color_map = {
        "success": COLOR_SUCCESS,
        "danger": COLOR_DANGER,
        "info": COLOR_PRIMARY,
        "warning": COLOR_ACCENT,
    }
    if status_label:
        status_label.config(text=message, fg=color_map.get(status_type, COLOR_PRIMARY))


# ---------------------------------------------------------------------------
# Main window / notebook
# ---------------------------------------------------------------------------
root = tk.Tk()
root.title("Smart Robot + JNGP Restaurant System")
root.geometry("900x650")
root.configure(bg=COLOR_BACKGROUND)

style = ttk.Style()
style.theme_create("CustomTheme", parent="alt", settings={
    "TNotebook": {"configure": {"tabmargins": [2, 5, 2, 0], "background": COLOR_SECONDARY}},
    "TNotebook.Tab": {
        "configure": {"padding": [10, 5], "background": COLOR_PRIMARY, "foreground": "white"},
        "map": {"background": [("selected", COLOR_FRAME_BG)],
                "foreground": [("selected", COLOR_PRIMARY)]},
    },
})
style.theme_use("CustomTheme")

tab_control = ttk.Notebook(root)
tab_restaurant = ttk.Frame(tab_control)
tab_robot = ttk.Frame(tab_control)
tab_control.add(tab_robot, text="Robot Controls")
tab_control.add(tab_restaurant, text="Restaurant System")
tab_control.pack(expand=1, fill="both")

# ---------------------------------------------------------------------------
# Robot Controls tab
# ---------------------------------------------------------------------------
frame_robot_top = tk.Frame(tab_robot, bg=COLOR_FRAME_BG, bd=2, relief="groove")
frame_robot_top.pack(side="top", fill="x", padx=10, pady=5)

canvas = tk.Canvas(frame_robot_top, width=400, height=300, bg="black")
canvas.pack(side="left", padx=5, pady=5)

frame_robot_controls = tk.Frame(frame_robot_top, bg=COLOR_FRAME_BG)
frame_robot_controls.pack(side="left", padx=5, pady=5, fill="y", expand=True)

tk.Label(frame_robot_controls, text="Robot Operation Mode", font=("Helvetica", 12, "bold"),
         bg=COLOR_FRAME_BG, fg=COLOR_SECONDARY).pack(pady=3)

toggle_button = tk.Button(frame_robot_controls, text="Switch to AUTO (CV2 Line Follower)", width=30,
                           bg=COLOR_SUCCESS, fg="white", command=toggle_control_mode,
                           activebackground="#3e8e41")
toggle_button.pack(pady=3)

status_label = tk.Label(frame_robot_controls, text=f"Control set to {control_mode}.",
                         font=("Helvetica", 9), fg=COLOR_PRIMARY, bg=COLOR_FRAME_BG)
status_label.pack(pady=3)

tk.Label(frame_robot_controls, text="CV2 Line Follow Color", font=("Helvetica", 11, "bold"),
         bg=COLOR_FRAME_BG, fg=COLOR_SECONDARY).pack(pady=5)

color_var = tk.StringVar(value=color_to_follow)
color_frame = tk.Frame(frame_robot_controls, bg=COLOR_FRAME_BG)
color_frame.pack(pady=3)
for color in COLOR_RANGES.keys():
    tk.Radiobutton(color_frame, text=color, variable=color_var, value=color,
                   command=update_color_choice, bg=COLOR_FRAME_BG,
                   activebackground=COLOR_BACKGROUND, fg=COLOR_SECONDARY).pack(side="left", padx=2)

tk.Label(frame_robot_controls, text="Route/Table Target (1-10)", font=("Helvetica", 11, "bold"),
         bg=COLOR_FRAME_BG, fg=COLOR_SECONDARY).pack(pady=5)

table_var = tk.StringVar(value=str(table_number))
table_frame_row1 = tk.Frame(frame_robot_controls, bg=COLOR_FRAME_BG)
table_frame_row1.pack()
table_frame_row2 = tk.Frame(frame_robot_controls, bg=COLOR_FRAME_BG)
table_frame_row2.pack()

for i in range(1, 6):
    tk.Radiobutton(table_frame_row1, text=f"T{i}", variable=table_var, value=str(i),
                   command=update_table_choice, bg=COLOR_FRAME_BG,
                   activebackground=COLOR_BACKGROUND, fg=COLOR_PRIMARY,
                   font=("Helvetica", 8)).pack(side="left", padx=3)
for i in range(6, 11):
    tk.Radiobutton(table_frame_row2, text=f"T{i}", variable=table_var, value=str(i),
                   command=update_table_choice, bg=COLOR_FRAME_BG,
                   activebackground=COLOR_BACKGROUND, fg=COLOR_PRIMARY,
                   font=("Helvetica", 8)).pack(side="left", padx=3)

table_number_label = tk.Label(frame_robot_controls, text=f"Current Target: Table {table_number}",
                               font=("Helvetica", 9), bg=COLOR_FRAME_BG, fg=COLOR_ACCENT)
table_number_label.pack(pady=3)

tk.Label(frame_robot_controls, text="Speed Settings (0-100)", font=("Helvetica", 12, "bold"),
         bg=COLOR_FRAME_BG, fg=COLOR_SECONDARY).pack(pady=5)

tk.Scale(frame_robot_controls, from_=0, to=100, orient="horizontal", length=150,
         label="Manual Speed", command=lambda v: globals().update(manual_speed=int(v)),
         bg=COLOR_FRAME_BG, fg=COLOR_PRIMARY, troughcolor=COLOR_BACKGROUND,
         highlightbackground=COLOR_FRAME_BG).pack(pady=2)

tk.Scale(frame_robot_controls, from_=0, to=100, orient="horizontal", length=150,
         label="Line-follow Speed (AUTO)", command=lambda v: globals().update(line_speed=int(v)),
         bg=COLOR_FRAME_BG, fg=COLOR_PRIMARY, troughcolor=COLOR_BACKGROUND,
         highlightbackground=COLOR_FRAME_BG).pack(pady=2)

frame_bottom_controls = tk.Frame(tab_robot, bg=COLOR_BACKGROUND, bd=1, relief="raised")
frame_bottom_controls.pack(side="top", fill="x", padx=10, pady=5)

frame_manual = tk.Frame(frame_bottom_controls, bg=COLOR_BACKGROUND, padx=5)
frame_manual.pack(side="left", padx=10, pady=5)

tk.Label(frame_manual, text="Manual Control & Stop", font=("Helvetica", 10, "bold"),
         bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).grid(row=0, column=0, columnspan=3, pady=2)

manual_control_buttons = []

btn_up = tk.Button(frame_manual, text="Forward", width=8, bg=COLOR_SUCCESS, fg="white",
                    activebackground="#3e8e41",
                    command=lambda: [forward(manual_speed), record_move("F"), root.after(300, stop)])
btn_up.grid(row=1, column=1, padx=2, pady=2)
manual_control_buttons.append(btn_up)

btn_down = tk.Button(frame_manual, text="Backward", width=8, bg=COLOR_DANGER, fg="white",
                      activebackground="#c43e30",
                      command=lambda: [backward(manual_speed), record_move("B"), root.after(300, stop)])
btn_down.grid(row=3, column=1, padx=2, pady=2)
manual_control_buttons.append(btn_down)

btn_left = tk.Button(frame_manual, text="Left", width=8, bg=COLOR_INFO, fg="white",
                      activebackground="#1e84d0",
                      command=lambda: [left(manual_speed), record_move("L"), root.after(300, stop)])
btn_left.grid(row=2, column=0, padx=2, pady=2)
manual_control_buttons.append(btn_left)

btn_right = tk.Button(frame_manual, text="Right", width=8, bg=COLOR_ACCENT, fg="white",
                       activebackground="#e68900",
                       command=lambda: [right(manual_speed), record_move("R"), root.after(300, stop)])
btn_right.grid(row=2, column=2, padx=2, pady=2)
manual_control_buttons.append(btn_right)

stop_button = tk.Button(frame_manual, text="STOP", width=8, bg="#333333", fg=COLOR_WARNING,
                         font=("Helvetica", 9, "bold"), command=stop, activebackground="#1a1a1a")
stop_button.grid(row=2, column=1, padx=2, pady=2)
manual_control_buttons.append(stop_button)

frame_route = tk.Frame(frame_bottom_controls, bg=COLOR_BACKGROUND, padx=10)
frame_route.pack(side="left", padx=20, pady=5)

tk.Label(frame_route, text="Route Management", font=("Helvetica", 10, "bold"),
         bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).grid(row=0, column=0, columnspan=2, pady=2)

tk.Button(frame_route, text="Record/Stop", width=12, bg="#880e4f", fg="white",
          activebackground="#5d0937",
          command=lambda: globals().update(recording=not recording)).grid(row=1, column=0, padx=5, pady=2)

tk.Button(frame_route, text="Play Route", width=12, bg="#4e342e", fg="white",
          activebackground="#3e2a26",
          command=lambda: threading.Thread(target=play_route, args=(load_route(),),
                                            daemon=True).start()).grid(row=1, column=1, padx=5, pady=2)

tk.Button(frame_route, text="Return Base", width=12, bg="#37474f", fg="white",
          command=return_to_base).grid(row=2, column=0, padx=5, pady=2)

tk.Button(frame_route, text="Save Route", width=12, bg=COLOR_PRIMARY, fg="white",
          activebackground="#005d52", command=save_route).grid(row=2, column=1, padx=5, pady=2)

# ---------------------------------------------------------------------------
# Restaurant System tab
# ---------------------------------------------------------------------------
frame_rest_top = tk.Frame(tab_restaurant, bg=COLOR_PRIMARY, bd=2, relief="groove")
frame_rest_top.pack(side="top", fill="x", padx=10, pady=5)

tk.Label(frame_rest_top, text="SMART SERVING RESTAURANT ROBOT", font=("Helvetica", 16, "bold"),
         bg=COLOR_PRIMARY, fg="white").pack(pady=3)
tk.Label(frame_rest_top, text="Jawaharlal Nehru Government Polytechnic", font=("Helvetica", 10),
         bg=COLOR_PRIMARY, fg="#b2dfdb").pack(pady=3)

canvas_content = tk.Canvas(tab_restaurant, bg=COLOR_BACKGROUND)
scrollbar = tk.Scrollbar(tab_restaurant, orient="vertical", command=canvas_content.yview)
scrollable_frame = tk.Frame(canvas_content, bg=COLOR_BACKGROUND)

scrollable_frame.bind(
    "<Configure>",
    lambda e: canvas_content.configure(scrollregion=canvas_content.bbox("all"))
)

canvas_content.create_window((0, 0), window=scrollable_frame, anchor="nw")
canvas_content.configure(yscrollcommand=scrollbar.set)
canvas_content.pack(side="left", fill="both", expand=True)
scrollbar.pack(side="right", fill="y")

frame_content = scrollable_frame


def clear_frame():
    for widget in frame_content.winfo_children():
        widget.destroy()


def show_home():
    clear_frame()
    frame_center = tk.Frame(frame_content, bg=COLOR_BACKGROUND)
    frame_center.pack(expand=True)

    tk.Label(frame_center, text="HOME PAGE", font=("Helvetica", 14, "bold"),
             bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).pack(pady=5)

    tk.Label(frame_center, text="Enter Your Name:", font=("Helvetica", 10),
             bg=COLOR_BACKGROUND, fg="#333333").pack()
    name_entry = tk.Entry(frame_center, font=("Helvetica", 10))
    name_entry.pack(pady=3)

    tk.Label(frame_center, text="Select Table (1-10)", font=("Helvetica", 10),
             bg=COLOR_BACKGROUND, fg="#333333").pack()

    table_frame_home_row1 = tk.Frame(frame_center, bg=COLOR_BACKGROUND)
    table_frame_home_row1.pack()
    table_frame_home_row2 = tk.Frame(frame_center, bg=COLOR_BACKGROUND)
    table_frame_home_row2.pack()

    for i in range(1, 6):
        tk.Radiobutton(table_frame_home_row1, text=f"T{i}", variable=table_var, value=str(i),
                       command=update_table_choice, bg=COLOR_BACKGROUND,
                       activebackground=COLOR_FRAME_BG, fg=COLOR_PRIMARY,
                       font=("Helvetica", 8)).pack(side="left", padx=3)
    for i in range(6, 11):
        tk.Radiobutton(table_frame_home_row2, text=f"T{i}", variable=table_var, value=str(i),
                       command=update_table_choice, bg=COLOR_BACKGROUND,
                       activebackground=COLOR_FRAME_BG, fg=COLOR_PRIMARY,
                       font=("Helvetica", 8)).pack(side="left", padx=3)

    def save_home_info():
        global user_name
        user_name = name_entry.get().strip() or "Guest"
        update_table_choice()
        tk.Label(frame_content, text=f"Welcome {user_name}! Table {table_number} selected.",
                 font=("Helvetica", 10, "bold"), fg=COLOR_SUCCESS, bg=COLOR_BACKGROUND).pack(pady=5)

    tk.Button(frame_content, text="Save Info", command=save_home_info, bg=COLOR_ACCENT,
              fg="white", activebackground="#e68900").pack(pady=5)


def show_menu():
    clear_frame()
    tk.Label(frame_content, text="MENU PAGE", font=("Helvetica", 14, "bold"),
             bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).pack(pady=5)

    for item in menu_items:
        card = tk.Frame(frame_content, bg=COLOR_FRAME_BG, bd=1, relief="raised", padx=5, pady=5)
        card.pack(side="top", fill="x", pady=2, padx=10)

        tk.Label(card, text=item["name"], font=("Helvetica", 10, "bold"),
                 bg=COLOR_FRAME_BG, fg=COLOR_SECONDARY).pack(side="left")
        tk.Label(card, text=f"{item['price']}", font=("Helvetica", 10),
                 bg=COLOR_FRAME_BG, fg=COLOR_DANGER).pack(side="left", padx=10)
        tk.Button(card, text="Add", command=lambda i=item: add_to_order(i), bg=COLOR_SUCCESS,
                  fg="white", activebackground="#3e8e41").pack(side="right")


def show_orders():
    clear_frame()
    tk.Label(frame_content, text="ORDERS PAGE", font=("Helvetica", 14, "bold"),
             bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).pack(pady=5)

    if not orders:
        tk.Label(frame_content, text="No orders yet", font=("Helvetica", 10),
                 bg=COLOR_BACKGROUND, fg="#333333").pack(pady=5)
        return

    for idx, item in enumerate(orders, start=1):
        tk.Label(frame_content, text=f"{idx}. {item['name']} - {item['price']}",
                 font=("Helvetica", 10), bg=COLOR_BACKGROUND, fg=COLOR_PRIMARY).pack(anchor="w", padx=10)


def show_summary():
    clear_frame()
    tk.Label(frame_content, text="SUMMARY PAGE", font=("Helvetica", 14, "bold"),
             bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).pack(pady=5)

    if not orders:
        tk.Label(frame_content, text="No orders yet", font=("Helvetica", 10),
                 bg=COLOR_BACKGROUND, fg="#333333").pack(pady=5)
        return

    total = sum(item["price"] for item in orders)
    for idx, item in enumerate(orders, start=1):
        tk.Label(frame_content, text=f"{idx}. {item['name']} - {item['price']}",
                 font=("Helvetica", 10), bg=COLOR_BACKGROUND, fg=COLOR_PRIMARY).pack(anchor="w", padx=10)

    tk.Label(frame_content, text=f"TOTAL BILL: {total}", font=("Helvetica", 12, "bold"),
             bg=COLOR_BACKGROUND, fg=COLOR_DANGER).pack(pady=5)

    tk.Button(frame_content, text=f"Send Robot to Table {table_number}", bg=COLOR_PRIMARY,
              fg="white", activebackground="#005d52",
              command=lambda: threading.Thread(target=play_route, args=(load_route(),),
                                                daemon=True).start()).pack(pady=10)


def show_gallery():
    clear_frame()
    tk.Label(frame_content, text="GALLERY PAGE", font=("Helvetica", 14, "bold"),
             bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).pack(pady=5)

    for i in range(1, 11):
        tk.Label(frame_content, text=f"[Image {i}]", bg="#cccccc", fg="#666666",
                 width=100, height=3).pack(pady=3, padx=10)


def show_guidance():
    clear_frame()
    tk.Label(frame_content, text="GUIDANCE PAGE", font=("Helvetica", 14, "bold"),
             bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).pack(pady=5)

    text = """Under the guidance of SRI R. CHANDU Sir
Jawaharlal Nehru Government Polytechnic, Ramanthapur, Hyderabad

Submitted by:
1. AMGOTH PRAVEEN - 23002-EE-119
2. CHEEKURTHI ARAVIND - 23002-EE-096
3. BOYA SURYA PRAKASH - 23002-EE-071
4. ALUGU ANKITH KUMAR - 23002-EE-412
5. DHARAVATH GANESH - 23002-EE-402
6. ARRABOINA AMULYA - 23002-EE-103
7. MUTA SHIVANI - 23002-EE-127
8. SAI NATH - 23002-EE-106
9. UMESH - 23002-EE-116
10. LAXMI PRASANNA"""

    tk.Label(frame_content, text=text, font=("Helvetica", 10), bg=COLOR_BACKGROUND,
             fg="#333333", justify="left").pack(pady=5, padx=10)


def show_about():
    clear_frame()
    tk.Label(frame_content, text="ABOUT PAGE", font=("Helvetica", 14, "bold"),
             bg=COLOR_BACKGROUND, fg=COLOR_SECONDARY).pack(pady=5)

    about = """Jawaharlal Nehru Government Polytechnic (JNGP)

Established in 1956, JNGP is a technical college located in Ramanthapur, Hyderabad.
It is recognized by the State Board of Technical Education & Training (SBTET) and
accredited by the All India Council for Technical Education (AICTE).

Admission to its diploma programs, including EEE, is based on the Telangana State
Polytechnic Common Entrance Test (TS POLYCET).

C21 curriculum for EEE
The C21 syllabus for EEE is structured to combine core subjects with practical
applications, including laboratory assessments, to ensure students are industry-ready."""

    tk.Label(frame_content, text=about, font=("Helvetica", 10), bg=COLOR_BACKGROUND,
             fg="#333333", justify="left").pack(pady=5, padx=10)


frame_nav = tk.Frame(tab_restaurant, bg=COLOR_SECONDARY)
frame_nav.pack(fill="x", padx=10)

for text, func in [
    ("Home", show_home),
    ("Menu", show_menu),
    ("Orders", show_orders),
    ("Summary", show_summary),
    ("Gallery", show_gallery),
    ("Guidance", show_guidance),
    ("About", show_about),
]:
    tk.Button(frame_nav, text=text, width=10, bg=COLOR_PRIMARY, fg="white", command=func,
              font=("Helvetica", 9), activebackground="#005d52").pack(side="left", padx=3, pady=3)


def add_to_order(item):
    orders.append(item)


# ---------------------------------------------------------------------------
# Camera loop
# ---------------------------------------------------------------------------
def update_camera():
    if cap is not None and cap.isOpened():
        ret, frame = cap.read()
        if ret:
            display_frame = frame.copy()

            if control_mode == "AUTO":
                hsv = cv2.cvtColor(display_frame, cv2.COLOR_BGR2HSV)
                lower_bound, upper_bound = COLOR_RANGES.get(color_to_follow, COLOR_RANGES["RED"])
                mask = cv2.inRange(hsv, np.array(lower_bound), np.array(upper_bound))
                contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(display_frame, contours, -1, (255, 0, 0), 2)
                cv2.putText(display_frame, f"AUTO ({color_to_follow})", (10, 20),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
                if OBSTACLE_DETECTED:
                    cv2.putText(display_frame, "STOP! OBSTACLE!", (10, 50),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            else:
                cv2.putText(display_frame, "MANUAL", (10, 20),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

            with frame_lock:
                latest_frame[0] = cv2.cvtColor(display_frame, cv2.COLOR_BGR2RGB)

            img = Image.fromarray(latest_frame[0])
            imgtk = ImageTk.PhotoImage(image=img)
            canvas.imgtk = imgtk
            canvas.create_image(0, 0, anchor="nw", image=imgtk)

    if running:
        root.after(30, update_camera)


def on_closing():
    global running
    running = False
    stop()
    try:
        if cap and cap.isOpened():
            cap.release()
    except Exception as e:
        print(f"Error releasing camera: {e}")
    cv2.destroyAllWindows()
    try:
        GPIO.cleanup()
    except AttributeError:
        pass
    if VOICE_ENGINE:
        VOICE_ENGINE.stop()
    root.destroy()


root.protocol("WM_DELETE_WINDOW", on_closing)


def start_threads():
    global cap
    try:
        cap = cv2.VideoCapture(0)
        cap.set(3, 400)
        cap.set(4, 300)
    except Exception as e:
        print(f"Error initializing camera: {e}")
        cap = None

    welcome_message = ("Hello! I am ROSIEE - the Smart Serving Robot of Jawaharlal Nehru "
                        "Government Polytechnic College, Ramanthapur. I'm here to serve you "
                        "delicious food with a smile. Please enjoy your meal, and have a "
                        "wonderful day!")
    threading.Thread(target=speak_welcome, args=(welcome_message,), daemon=True).start()
    threading.Thread(target=line_follow_loop, daemon=True).start()

    # update_camera() touches Tkinter widgets, which is not thread-safe.
    # Schedule it on the main thread via root.after instead of calling it
    # directly here (this function runs in a background thread).
    root.after(0, update_camera)
    root.after(0, update_table_choice)


threading.Thread(target=start_threads, daemon=True).start()

for btn in manual_control_buttons:
    btn.config(state="normal")

root.mainloop()
