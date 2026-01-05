import tkinter as tk
from tkinter import scrolledtext
import queue
import threading

class ChatGUI:
    def __init__(self, request_queue: queue.Queue):
        self.root = tk.Tk()
        self.root.title("AI Assistant Info")
        self.root.geometry("600x800")
        
        self.text_area = scrolledtext.ScrolledText(self.root, wrap=tk.WORD, font=("Meiryo", 10))
        self.text_area.pack(expand=True, fill='both', padx=10, pady=10)
        
        self.copy_btn = tk.Button(self.root, text="ログを全てコピー", command=self.copy_to_clipboard, font=("Meiryo", 10))
        self.copy_btn.pack(pady=5)
        
        self.request_queue = request_queue
        self.root.after(100, self.process_queue)

    def copy_to_clipboard(self):
        try:
            content = self.text_area.get("1.0", tk.END)
            self.root.clipboard_clear()
            self.root.clipboard_append(content)
            self.root.update()
            print("📋 ログをクリップボードにコピーしました")
        except Exception as e:
            print(f"Copy Error: {e}")

    def process_queue(self):
        try:
            while True:
                msg_type, content = self.request_queue.get_nowait()
                if msg_type == "USER":
                    self.append_log(f"\nYou: {content}\n", "user")
                elif msg_type == "BOT":
                    self.append_log(f"Bot: {content}\n", "bot")
                elif msg_type == "TOOL":
                    self.append_log(f"🛠️ Info:\n{content}\n", "tool")
                elif msg_type == "SYSTEM":
                    self.append_log(f"System: {content}\n", "system")
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self.process_queue)

    def append_log(self, text, tag):
        self.text_area.configure(state='normal')
        self.text_area.insert(tk.END, text, tag)
        self.text_area.see(tk.END)
        self.text_area.configure(state='disabled')

    def start(self):
        self.text_area.tag_config("user", foreground="blue")
        self.text_area.tag_config("bot", foreground="black")
        self.text_area.tag_config("tool", foreground="green")
        self.text_area.tag_config("system", foreground="gray")
        
        self.root.mainloop()

if __name__ == "__main__":
    q = queue.Queue()
    gui = ChatGUI(q)
    gui.start()
