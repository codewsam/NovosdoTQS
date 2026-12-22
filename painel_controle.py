# -*- coding: utf-8 -*-
"""
Janela flutuante Always-On-Top de controle para encerrar o plugin de armação contínua.
Permanece sempre visível (fixa no topo) sem minimizar enquanto o usuário trabalha no EAG.
"""
import os
import sys
import time
import ctypes
import tkinter as tk


def main():
    flag_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "laje_parar.flag")

    root = tk.Tk()
    root.title("G3 - Parar Armação")

    # Dimensões e posicionamento no canto inferior direito da tela
    largura = 260
    altura = 100
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    pos_x = max(10, screen_w - largura - 30)
    pos_y = max(10, screen_h - altura - 80)

    root.geometry(f"{largura}x{altura}+{pos_x}+{pos_y}")
    root.resizable(False, False)
    root.attributes("-topmost", True)  # Sempre no topo (não minimiza nem fica atrás do EAG)
    root.configure(bg="#13111c")

    # Manter Always-on-top de forma garantida
    def keep_on_top():
        try:
            root.attributes("-topmost", True)
            root.lift()
            root.after(500, keep_on_top)
        except:
            pass

    root.after(100, keep_on_top)

    def parar():
        try:
            with open(flag_path, "w", encoding="utf-8") as f:
                f.write("PARAR")
        except:
            pass

        # Enviar ESC via hardware input para cancelar o GetPoint do EAG instantaneamente
        try:
            user32 = ctypes.windll.user32
            VK_ESCAPE = 0x1B
            # Envia ESC duas vezes para garantir desativação de qualquer comando ativo no EAG
            for _ in range(2):
                user32.keybd_event(VK_ESCAPE, 0, 0, 0)
                time.sleep(0.02)
                user32.keybd_event(VK_ESCAPE, 0, 2, 0)
                time.sleep(0.02)
        except:
            pass

        try:
            root.destroy()
        except:
            pass

    root.protocol("WM_DELETE_WINDOW", parar)

    header = tk.Frame(root, bg="#13111c")
    header.pack(fill="x", padx=10, pady=(8, 4))

    lbl_title = tk.Label(header, text="⚡ Armação Contínua", font=("Segoe UI", 9, "bold"), fg="#c084fc", bg="#13111c")
    lbl_title.pack(side="left")

    lbl_badge = tk.Label(header, text="📌 FIXO NO TOPO", font=("Segoe UI", 7, "bold"), fg="#4ade80", bg="#14532d", padx=6, pady=2)
    lbl_badge.pack(side="right")

    btn = tk.Button(
        root,
        text="⏹️ PARAR / CONCLUIR",
        font=("Segoe UI", 10, "bold"),
        bg="#dc2626",
        fg="#ffffff",
        activebackground="#ef4444",
        activeforeground="#ffffff",
        relief="flat",
        bd=0,
        padx=10,
        pady=7,
        cursor="hand2",
        command=parar
    )
    btn.pack(fill="x", padx=10, pady=(2, 8))

    root.mainloop()


if __name__ == "__main__":
    main()

