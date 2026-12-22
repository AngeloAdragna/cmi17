"""Interface tkinter pour visualiser et jouer le competitive MDP.

Affiche la grille, les positions des deux joueurs, et pour chaque etat les
politiques mixtes a l'equilibre (si equilibrium.pkl existe a cote de ce
fichier). Quatre modes de jeu : equilibre vs equilibre (observation pure),
ou controle manuel d'un ou des deux joueurs au clavier.

Lancement :
    python gui_app.py
"""

import os
import pickle
import random
import tkinter as tk
from tkinter import ttk, messagebox

import pyspiel
import pursuit_game as pg  # l'import enregistre le jeu aupres d'OpenSpiel

# --------------------------------------------------------------- palette
BG = "#F5F6FA"
CARD = "#FFFFFF"
ACCENT = "#5A709F"
ACCENT_DARK = "#3D5080"
ACCENT_LIGHT = "#E8ECF4"
CORAL = "#EA7160"
CORAL_DARK = "#D45A4A"
CORAL_LIGHT = "#FDECEA"
SUCCESS = "#4CAF50"
SUCCESS_LIGHT = "#E8F5E9"
WARNING = "#FF9800"
TEXT = "#212121"
TEXT_MUTED = "#616161"
BORDER = "#E0E0E0"
FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI", 13, "bold")
FONT_MONO = ("Consolas", 10)

CELL_SIZE = 64
MARGIN = 12
TRACK_WIDTH = 220

# touches -> action (voir pursuit_game._ACTION_NAMES = STAY, UP, DOWN, LEFT, RIGHT)
ARROW_KEYS = {"Up": 1, "Down": 2, "Left": 3, "Right": 4, "space": 0}
ZQSD_KEYS = {"z": 1, "Z": 1, "s": 2, "S": 2, "q": 3, "Q": 3, "d": 4, "D": 4, "a": 0, "A": 0}

MODES = [
    "Equilibre vs Equilibre (observation)",
    "Vous = Poursuivant (fleches) vs Equilibre",
    "Equilibre vs Vous = Evadé (fleches)",
    "Vous vs Vous (fleches = Poursuivant, ZQSD = Evadé)",
]


def card(parent, **kw):
    f = tk.Frame(parent, bg=CARD, highlightbackground=BORDER,
                 highlightthickness=1, bd=0)
    f.configure(**kw)
    return f


class PursuitEvasionGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Competitive MDP — Poursuite / Evasion")
        self.configure(bg=BG)
        self.resizable(False, False)

        self.game = pyspiel.load_game("python_pursuit_evasion")
        self.values, self.policy0, self.policy1 = self._load_equilibrium()

        self.state = self.game.new_initial_state()
        self.auto_running = False
        self.speed_ms = tk.IntVar(value=500)
        self.mode = tk.StringVar(value=MODES[0])
        self.log_lines = []

        self._build_layout()
        self._bind_keys()
        self.refresh()

    # ------------------------------------------------------------- donnees
    def _load_equilibrium(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "equilibrium.pkl")
        if os.path.exists(path):
            with open(path, "rb") as fh:
                sol = pickle.load(fh)
            return sol["values"], sol["policy0"], sol["policy1"]
        return None, None, None

    def _has_equilibrium(self):
        return self.policy0 is not None

    # ------------------------------------------------------------- UI
    def _build_layout(self):
        outer = tk.Frame(self, bg=BG, padx=16, pady=16)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(outer, bg=BG)
        header.pack(fill="x", pady=(0, 12))
        tk.Label(header, text="Poursuite / Evasion — jeu de Markov competitif",
                  font=FONT_TITLE, bg=BG, fg=TEXT).pack(side="left")
        status = "equilibre charge" if self._has_equilibrium() else "equilibrium.pkl absent — mode aleatoire"
        color = SUCCESS if self._has_equilibrium() else WARNING
        self.equi_badge = tk.Label(header, text=status, font=FONT, bg=BG, fg=color)
        self.equi_badge.pack(side="right")

        body = tk.Frame(outer, bg=BG)
        body.pack(fill="both", expand=True)

        # ---- colonne gauche : plateau
        board_card = card(body, padx=MARGIN, pady=MARGIN)
        board_card.pack(side="left", padx=(0, 16))
        w = pg.NUM_COLS * CELL_SIZE
        h = pg.NUM_ROWS * CELL_SIZE
        self.canvas = tk.Canvas(board_card, width=w, height=h, bg=CARD,
                                 highlightthickness=0)
        self.canvas.pack()

        legend = tk.Frame(board_card, bg=CARD)
        legend.pack(fill="x", pady=(10, 0))
        self._legend_dot(legend, ACCENT, "Poursuivant (P)")
        self._legend_dot(legend, CORAL, "Evadé (E)")

        # ---- colonne droite : controles + politiques + journal
        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        ctrl_card = card(right, padx=MARGIN, pady=MARGIN)
        ctrl_card.pack(fill="x", pady=(0, 10))
        tk.Label(ctrl_card, text="Mode de jeu", font=FONT_BOLD, bg=CARD,
                  fg=TEXT).grid(row=0, column=0, sticky="w")
        mode_box = ttk.Combobox(ctrl_card, textvariable=self.mode, values=MODES,
                                 state="readonly", width=42)
        mode_box.grid(row=1, column=0, columnspan=4, sticky="we", pady=(2, 10))
        mode_box.bind("<<ComboboxSelected>>", lambda e: self._on_mode_change())
        # rend le focus a la fenetre, sinon la fleche bas rouvre le menu
        mode_box.bind("<<ComboboxSelected>>", lambda e: self.focus_set(), add="+")

        self.btn_step = tk.Button(ctrl_card, text="Pas", command=self.step_auto,
                                   bg=ACCENT, fg="white", font=FONT_BOLD,
                                   relief="flat", padx=14, pady=6,
                                   activebackground=ACCENT_DARK, activeforeground="white")
        self.btn_step.grid(row=2, column=0, padx=(0, 6))

        self.btn_auto = tk.Button(ctrl_card, text="Auto ▶", command=self.toggle_auto,
                                   bg=CORAL, fg="white", font=FONT_BOLD,
                                   relief="flat", padx=14, pady=6,
                                   activebackground=CORAL_DARK, activeforeground="white")
        self.btn_auto.grid(row=2, column=1, padx=6)

        tk.Button(ctrl_card, text="Nouvelle partie", command=self.reset_game,
                  bg=CARD, fg=TEXT, font=FONT, relief="flat", bd=1,
                  highlightbackground=BORDER, highlightthickness=1,
                  padx=12, pady=6).grid(row=2, column=2, padx=6)

        tk.Label(ctrl_card, text="Vitesse", font=FONT, bg=CARD,
                  fg=TEXT_MUTED).grid(row=2, column=3, padx=(12, 4))
        tk.Scale(ctrl_card, from_=1000, to=100, orient="horizontal",
                 variable=self.speed_ms, showvalue=False, length=90,
                 bg=CARD, highlightthickness=0, troughcolor=ACCENT_LIGHT,
                 fg=ACCENT).grid(row=2, column=4)

        # ---- etat courant
        info_card = card(right, padx=MARGIN, pady=MARGIN)
        info_card.pack(fill="x", pady=(0, 10))
        self.info_labels = {}
        for i, key in enumerate(["tour", "distance", "valeur", "resultat"]):
            tk.Label(info_card, text=key.capitalize() + " :", font=FONT,
                      bg=CARD, fg=TEXT_MUTED).grid(row=0, column=2 * i, sticky="w")
            lbl = tk.Label(info_card, text="-", font=FONT_BOLD, bg=CARD, fg=TEXT)
            lbl.grid(row=0, column=2 * i + 1, sticky="w", padx=(4, 16))
            self.info_labels[key] = lbl

        # ---- politiques mixtes
        policy_card = card(right, padx=MARGIN, pady=MARGIN)
        policy_card.pack(fill="x", pady=(0, 10))
        tk.Label(policy_card, text="Politique mixte a l'etat courant",
                  font=FONT_BOLD, bg=CARD, fg=TEXT).pack(anchor="w")
        self.policy_frame0 = self._build_policy_bars(policy_card, "Poursuivant", ACCENT)
        self.policy_frame1 = self._build_policy_bars(policy_card, "Evadé", CORAL)

        # ---- journal
        log_card = card(right, padx=MARGIN, pady=MARGIN)
        log_card.pack(fill="both", expand=True)
        tk.Label(log_card, text="Journal", font=FONT_BOLD, bg=CARD,
                  fg=TEXT).pack(anchor="w")
        self.log_text = tk.Text(log_card, height=8, width=48, font=FONT_MONO,
                                 bg=CARD, fg=TEXT_MUTED, relief="flat",
                                 state="disabled", wrap="word")
        self.log_text.pack(fill="both", expand=True, pady=(4, 0))

        self.hint_label = tk.Label(outer, text="", font=FONT, bg=BG, fg=TEXT_MUTED)
        self.hint_label.pack(anchor="w", pady=(10, 0))
        self._on_mode_change()

    def _legend_dot(self, parent, color, text):
        row = tk.Frame(parent, bg=CARD)
        row.pack(side="left", padx=(0, 16))
        tk.Canvas(row, width=14, height=14, bg=CARD, highlightthickness=0).pack(
            side="left")
        dot = tk.Canvas(row, width=14, height=14, bg=CARD, highlightthickness=0)
        dot.pack(side="left")
        dot.create_oval(1, 1, 13, 13, fill=color, outline="")
        tk.Label(row, text=" " + text, font=FONT, bg=CARD, fg=TEXT_MUTED).pack(
            side="left")

    def _build_policy_bars(self, parent, label, color):
        frame = tk.Frame(parent, bg=CARD)
        frame.pack(fill="x", pady=(8, 0))
        tk.Label(frame, text=label, font=FONT, bg=CARD, fg=TEXT_MUTED).pack(
            anchor="w")
        bars = {}
        for a in range(pg.NUM_ACTIONS):
            row = tk.Frame(frame, bg=CARD)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=pg._ACTION_NAMES[a], font=FONT, bg=CARD,
                      fg=TEXT, width=7, anchor="w").pack(side="left")
            track = tk.Frame(row, bg=ACCENT_LIGHT, height=14, width=TRACK_WIDTH)
            track.pack(side="left", padx=(4, 6))
            track.pack_propagate(False)
            fill = tk.Frame(track, bg=color, height=14, width=0)
            fill.place(x=0, y=0)
            pct = tk.Label(row, text="0 %", font=FONT, bg=CARD, fg=TEXT_MUTED,
                            width=5)
            pct.pack(side="left")
            bars[a] = (track, fill, pct)
        return bars

    # --------------------------------------------------------------- clavier
    def _bind_keys(self):
        self.bind("<Key>", self._on_key)

    def _on_key(self, event):
        mode = self.mode.get()
        if self.state.is_terminal() or not self.state.is_simultaneous_node():
            return

        if mode == MODES[1]:        # humain = poursuivant
            if event.keysym in ARROW_KEYS:
                self._human_step(0, ARROW_KEYS[event.keysym])
        elif mode == MODES[2]:      # humain = evadé
            if event.keysym in ARROW_KEYS:
                self._human_step(1, ARROW_KEYS[event.keysym])
        elif mode == MODES[3]:      # humain vs humain : on accumule les 2 touches
            if event.keysym in ARROW_KEYS:
                self._pending0 = ARROW_KEYS[event.keysym]
            elif event.char in ZQSD_KEYS:
                self._pending1 = ZQSD_KEYS[event.char]
            if getattr(self, "_pending0", None) is not None and \
               getattr(self, "_pending1", None) is not None:
                a0, a1 = self._pending0, self._pending1
                self._pending0 = self._pending1 = None
                self._apply_joint(a0, a1)

    def _human_step(self, human_player, action):
        key = self.state.state_key()
        if human_player == 0:
            a0 = action
            a1 = self._sample(self.policy1, key)
        else:
            a1 = action
            a0 = self._sample(self.policy0, key)
        self._apply_joint(a0, a1)

    # --------------------------------------------------------------- logique
    def _sample(self, policy, key):
        if policy is not None and key in policy:
            probs = [max(0.0, p) for p in policy[key]]
            total = sum(probs)
            if total > 0:
                return random.choices(range(pg.NUM_ACTIONS),
                                       weights=probs, k=1)[0]
        return random.randrange(pg.NUM_ACTIONS)

    def _apply_joint(self, a0, a1):
        self.state.apply_actions([int(a0), int(a1)])
        while self.state.is_chance_node():
            outcomes, probs = zip(*self.state.chance_outcomes())
            outcome = random.choices(outcomes, weights=probs, k=1)[0]
            self.state.apply_action(int(outcome))
        self._log(f"Poursuivant:{pg._ACTION_NAMES[a0]}  "
                   f"Evadé:{pg._ACTION_NAMES[a1]}")
        self.refresh()

    def step_auto(self):
        """Avance d'un tour en mode equilibre vs equilibre (bouton Pas)."""
        if self.state.is_terminal():
            return
        key = self.state.state_key()
        a0 = self._sample(self.policy0, key)
        a1 = self._sample(self.policy1, key)
        self._apply_joint(a0, a1)

    def toggle_auto(self):
        self.auto_running = not self.auto_running
        self.btn_auto.configure(text="⏸ Pause" if self.auto_running else "Auto ▶")
        if self.auto_running:
            self._auto_tick()

    def _auto_tick(self):
        if not self.auto_running:
            return
        if self.state.is_terminal():
            self.auto_running = False
            self.btn_auto.configure(text="Auto ▶")
            return
        self.step_auto()
        self.after(self.speed_ms.get(), self._auto_tick)

    def reset_game(self):
        self.auto_running = False
        self.btn_auto.configure(text="Auto ▶")
        self.state = self.game.new_initial_state()
        self._pending0 = self._pending1 = None
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        self.log_lines = []
        self.refresh()

    def _on_mode_change(self):
        mode = self.mode.get()
        hints = {
            MODES[0]: "Utilisez les boutons Pas / Auto pour avancer.",
            MODES[1]: "Fleches du clavier pour deplacer le Poursuivant. "
                       "L'Evadé joue l'equilibre (ou aleatoire si absent).",
            MODES[2]: "Fleches du clavier pour deplacer l'Evadé. "
                       "Le Poursuivant joue l'equilibre (ou aleatoire si absent).",
            MODES[3]: "Fleches = Poursuivant, ZQSD = Evadé. "
                       "Les deux actions sont jouees des que les deux sont choisies.",
        }
        self.hint_label.configure(text=hints[mode])
        manual = mode != MODES[0]
        self.btn_step.configure(state="disabled" if manual else "normal")
        self.btn_auto.configure(state="disabled" if manual else "normal")
        if manual:
            self.auto_running = False

    # --------------------------------------------------------------- affichage
    def _log(self, text):
        self.log_lines.append(text)
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def refresh(self):
        self._draw_board()
        self._update_info()
        self._update_policy_bars()

    def _draw_board(self):
        self.canvas.delete("all")
        for r in range(pg.NUM_ROWS):
            for c in range(pg.NUM_COLS):
                x0, y0 = c * CELL_SIZE, r * CELL_SIZE
                x1, y1 = x0 + CELL_SIZE, y0 + CELL_SIZE
                self.canvas.create_rectangle(x0, y0, x1, y1, fill=BG,
                                              outline=BORDER)

        pursuer = self.state._pursuer
        evader = self.state._evader
        captured = pursuer == evader

        def center(cell):
            r, c = cell
            return c * CELL_SIZE + CELL_SIZE // 2, r * CELL_SIZE + CELL_SIZE // 2

        if captured:
            x, y = center(pursuer)
            self.canvas.create_oval(x - 22, y - 22, x + 22, y + 22,
                                     fill=SUCCESS_LIGHT, outline=SUCCESS, width=2)
            self.canvas.create_text(x, y, text="X", font=FONT_TITLE, fill=SUCCESS)
        else:
            x, y = center(pursuer)
            self.canvas.create_oval(x - 20, y - 20, x + 20, y + 20,
                                     fill=ACCENT, outline="")
            self.canvas.create_text(x, y, text="P", font=FONT_BOLD, fill="white")
            x, y = center(evader)
            self.canvas.create_oval(x - 20, y - 20, x + 20, y + 20,
                                     fill=CORAL, outline="")
            self.canvas.create_text(x, y, text="E", font=FONT_BOLD, fill="white")

    def _update_info(self):
        self.info_labels["tour"].configure(text=str(self.state._turn))
        p, e = self.state._pursuer, self.state._evader
        dist = max(abs(p[0] - e[0]), abs(p[1] - e[1]))
        self.info_labels["distance"].configure(text=str(dist))

        key = self.state.state_key()
        if self.values is not None and key in self.values:
            self.info_labels["valeur"].configure(text=f"{self.values[key]:+.3f}")
        else:
            self.info_labels["valeur"].configure(text="-")

        if self.state.is_terminal():
            result = "Capture !" if self.state.captured() else "Evadé gagne (horizon)"
            color = SUCCESS if self.state.captured() else CORAL_DARK
            self.info_labels["resultat"].configure(text=result, fg=color)
        else:
            self.info_labels["resultat"].configure(text="en cours", fg=TEXT)

    def _update_policy_bars(self):
        key = self.state.state_key()
        terminal = self.state.is_terminal()
        self._fill_bars(self.policy_frame0, self.policy0, key, terminal)
        self._fill_bars(self.policy_frame1, self.policy1, key, terminal)

    def _fill_bars(self, bars, policy, key, terminal):
        """Remplit les barres de politique mixte.

        - etat terminal / capture : rien a jouer -> barres vides.
        - equilibre charge mais etat absent (ne devrait pas arriver pour un
          etat non terminal) : barres vides, par securite.
        - pas d'equilibre charge : uniforme sur les 5 actions (mode aleatoire).
        """
        if terminal:
            probs = [0.0] * pg.NUM_ACTIONS
        elif policy is not None:
            probs = policy.get(key, [0.0] * pg.NUM_ACTIONS)
        else:
            probs = [1.0 / pg.NUM_ACTIONS] * pg.NUM_ACTIONS

        for a, (track, fill, pct) in bars.items():
            p = max(0.0, min(1.0, float(probs[a])))
            width = int(TRACK_WIDTH * p)
            fill.configure(width=width)
            pct.configure(text=f"{p * 100:.0f} %")


if __name__ == "__main__":
    try:
        app = PursuitEvasionGUI()
    except pyspiel.SpielError as exc:
        messagebox.showerror("Erreur OpenSpiel", str(exc))
        raise
    app.mainloop()
