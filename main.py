
import time
import json
import queue
import wave
import io
import re
import numpy as np
import sounddevice as sd
import soundfile as sf
import webrtcvad
import requests
import subprocess
import webbrowser
import wikipedia
import threading
from faster_whisper import WhisperModel
from duckduckgo_search import DDGS
from gui import ChatGUI

class VoiceAssistant:
    def __init__(self, gui_queue):
        self.gui_queue = gui_queue
        self.load_config()
        
        # Audio Settings
        self.sample_rate = self.config["audio"]["sample_rate"]
        self.frame_ms = self.config["audio"]["frame_ms"]
        self.frame_samples = int(self.sample_rate * self.frame_ms / 1000)
        self.vad_mode = self.config["audio"]["vad_mode"]
        self.start_voiced_frames = self.config["audio"]["start_voiced_frames"]
        self.end_silence_frames = int(self.config["audio"]["end_silence_duration_ms"] / self.frame_ms)
        
        # Model Settings
        self.whisper_model_size = self.config["whisper"]["model_size"]
        self.whisper_device = self.config["whisper"]["device"]
        self.whisper_compute_type = self.config["whisper"]["compute_type"]
        
        # Ollama Settings
        self.ollama_base = self.config["ollama"]["base_url"]
        self.ollama_model = self.config["ollama"]["model"]
        self.max_turns = self.config["ollama"]["max_turns"]
        
        # VoiceVox Settings
        self.voicevox_base = self.config["voicevox"]["base_url"]
        self.voicevox_speaker = self.config["voicevox"]["speaker_id"]
        
        # Prompts
        self.system_prompt = self.config["prompts"]["system_prompt"]
        self.router_prompt = self.config["prompts"]["intent_router_prompt"]
        
        wikipedia.set_lang("ja")
        self.whisper = None

    def load_config(self):
        try:
            with open("config.json", "r", encoding="utf-8") as f:
                self.config = json.load(f)
        except Exception as e:
            print(f"Config Load Error: {e}")
            # Fallback (optional, or just raise)
            raise e

    def load_models(self):
        print("Whisperモデル読み込み中...")
        try:
            self.whisper = WhisperModel(self.whisper_model_size, device=self.whisper_device, compute_type=self.whisper_compute_type)
        except Exception as e:
            print(f"Whisper Load Error: {e}")
            return False
        
        print(f"準備完了 (Model: {self.ollama_model})")
        self.gui_queue.put(("SYSTEM", f"準備完了\nModel: {self.ollama_model}"))
        return True

    def record_utterance(self):
        vad = webrtcvad.Vad(self.vad_mode)
        q = queue.Queue()
        
        def callback(indata, frames, time_info, status):
            q.put(indata.copy())
            
        print("\n話してください...")
        voiced_count = 0
        silence_count = 0
        in_speech = False
        chunks = []
        
        with sd.InputStream(samplerate=self.sample_rate, channels=1, dtype="int16", blocksize=self.frame_samples, callback=callback):
            while True:
                frame = q.get()
                pcm16 = frame.reshape(-1).tobytes()
                is_speech = vad.is_speech(pcm16, self.sample_rate)
                
                if not in_speech:
                    if is_speech:
                        voiced_count += 1
                        chunks.append(frame)
                        if voiced_count >= self.start_voiced_frames:
                            in_speech = True
                            print("   (検知中...)")
                            silence_count = 0
                    else:
                        voiced_count = 0
                        if len(chunks) > 0: chunks = []
                else:
                    chunks.append(frame)
                    if is_speech:
                        silence_count = 0
                    else:
                        silence_count += 1
                        if silence_count >= self.end_silence_frames:
                            break
                            
        if not chunks: return np.array([], dtype=np.int16)
        return np.concatenate(chunks, axis=0).astype(np.int16).reshape(-1)

    def transcribe(self, audio_i16):
        audio_f32 = (audio_i16.astype(np.float32) / 32768.0)
        segments, _ = self.whisper.transcribe(audio_f32, language="ja", beam_size=5, vad_filter=False)
        return "".join(seg.text for seg in segments).strip()

    def search_hybrid(self, query):
        print(f"検索実行: {query}")
        results = []
        try:
            wiki_pages = wikipedia.search(query, results=1)
            if wiki_pages:
                summary = wikipedia.summary(wiki_pages[0], sentences=3)
                results.append(f"【Wikipedia ({wiki_pages[0]})】:\n{summary}")
        except Exception:
            pass
            
        try:
            ddg_gen = DDGS().text(query, region='jp-jp', max_results=5)
            ddg_results = list(ddg_gen) if ddg_gen else []
            if ddg_results:
                text_res = "\n".join([f"- {r['title']} ({r.get('href', '')})\n  {r['body']}" for r in ddg_results])
                results.append(f"【Web検索結果】:\n{text_res}")
        except Exception:
            pass

        sources = {"Qiita": "site:qiita.com", "Zenn": "site:zenn.dev"}
        for label, site_filter in sources.items():
            try:
                site_query = f"{query} {site_filter}"
                site_gen = DDGS().text(site_query, region='jp-jp', max_results=2)
                site_results = list(site_gen) if site_gen else []
                if site_results:
                    text_res = "\n".join([f"- {r['title']} ({r.get('href', '')})\n  {r['body']}" for r in site_results])
                    results.append(f"【{label}】:\n{text_res}")
            except Exception:
                pass

        if not results:
            return "検索結果が見つかりませんでした。"
        return "\n\n".join(results)

    def open_app(self, app_name):
        print(f"アプリ起動: {app_name}")
        normalized = app_name.replace(" ", "").replace("　", "").lower()
        apps = {
            "メモ帳": "notepad.exe", "notepad": "notepad.exe",
            "電卓": "calc.exe", "calculator": "calc.exe",
            "エクスプローラー": "explorer.exe", "explorer": "explorer.exe",
            "ブラウザ": "msedge.exe", "edge": "msedge.exe", "chrome": "chrome.exe",
            "設定": "start ms-settings:", "settings": "start ms-settings:",
            "コマンドプロンプト": "start cmd.exe", "cmd": "start cmd.exe",
            "ターミナル": "wt.exe",
        }
        cmd = apps.get(normalized, app_name)
        try:
            subprocess.Popen(cmd, shell=True)
            return f"{app_name}を起動しました。"
        except Exception as e:
            return f"{app_name}の起動に失敗しました: {e}"

    def control_music(self):
        webbrowser.open("https://www.youtube.com")
        return "YouTubeを開きました。"

    def analyze_intent(self, text):
        try:
            messages = [{"role": "system", "content": self.router_prompt}, {"role": "user", "content": f"User Input: {text}\nOutput:"}]
            res = requests.post(f"{self.ollama_base}/api/chat", json={
                "model": self.ollama_model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0.0, "num_predict": 20}
            }, timeout=10)
            content = res.json()["message"]["content"].strip()
            print(f"判定: {content}")
            if "SEARCH:" in content:
                parts = content.split("SEARCH:")
                if len(parts) > 1:
                    return parts[1].strip().split("\n")[0]
            return None
        except Exception as e:
            print(f"Router Error: {e}")
            return None

    def ollama_chat(self, conversation):
        try:
            r = requests.post(f"{self.ollama_base}/api/chat", json={"model": self.ollama_model, "messages": conversation, "stream": False}, timeout=60)
            r.raise_for_status()
            content = r.json()["message"]["content"].strip()
            return content if content else "すみません、うまく言葉にできませんでした。"
        except Exception as e:
            print(f"Ollama Error: {e}")
            return "申し訳ありません。エラーが発生しました。"

    def voicevox_tts(self, text):
        try:
            q = requests.post(f"{self.voicevox_base}/audio_query", params={"text": text, "speaker": self.voicevox_speaker}).json()
            s = requests.post(f"{self.voicevox_base}/synthesis", params={"speaker": self.voicevox_speaker}, json=q)
            with sf.SoundFile(io.BytesIO(s.content)) as f:
                return f.read(dtype="float32"), f.samplerate
        except Exception as e:
            print(f"VoiceVox Error: {e}")
            return None, None

    def play_audio(self, audio, sr):
        if audio is not None:
            sd.play(audio, sr)
            sd.wait()

    def filter_text(self, text):
        display = text
        spoken = text
        lines = text.split('\n')
        list_lines = [line for line in lines if re.match(r'^\s*[-*•1-9]\.?\s+', line)]
        if len(list_lines) >= 3 or len(lines) >= 10:
            spoken = re.sub(r'(\n\s*[-*•1-9]\.?\s+.*)+', '\n（詳しい内容は画面をご覧ください）', text, flags=re.DOTALL)
        return display, spoken

    def process_tool_command(self, response_text):
        pattern = r"(?:\[\[|【)([A-Z]+)\s*[:：](.*?)(?:\]\]|】)"
        match = re.search(pattern, response_text)
        if match:
            cmd = match.group(1)
            args = match.group(2).strip()
            if cmd == "SEARCH":
                res = self.search_hybrid(args)
                return f"検索システムからの報告:\n{res}\n\nこの情報を元に回答してください。"
            elif cmd == "OPEN":
                return self.open_app(args)
            elif cmd == "MUSIC":
                return self.control_music()
        return None

    def trim_history(self, conversation):
        return conversation[:1] + conversation[1:][-2*self.max_turns:]

    def run(self):
        if not self.load_models():
            return

        conversation = [{"role": "system", "content": self.system_prompt}]

        try:
            while True:
                audio = self.record_utterance()
                if audio.size < self.sample_rate * 0.5: continue

                transcript = self.transcribe(audio)
                if not transcript: continue

                print(f"You: {transcript}")
                self.gui_queue.put(("USER", transcript))

                search_query = self.analyze_intent(transcript)
                forced_context = ""

                if search_query:
                    self.gui_queue.put(("SYSTEM", f"検索が必要と判断しました: {search_query}"))
                    tool_out = self.search_hybrid(search_query)
                    self.gui_queue.put(("TOOL", tool_out))
                    forced_context = f"【先行検索結果】\n{tool_out}\n\nこの情報を元に回答してください。"

                final_user_content = transcript
                if forced_context:
                    final_user_content += f"\n\n{forced_context}"

                conversation.append({"role": "user", "content": final_user_content})
                conversation = self.trim_history(conversation)

                print("AI思考中...")
                reply = self.ollama_chat(conversation)
                print(f"AI(raw): {reply}")

                tool_res = self.process_tool_command(reply)
                final_reply = reply

                if tool_res:
                    print(f"🔧 Tool Result: {tool_res[:100]}...")
                    self.gui_queue.put(("TOOL", tool_res))
                    follow_up = (
                        "【ツール実行結果】\n"
                        f"{tool_res}\n\n"
                        "上の情報をもとに、共通している内容を優先し、"
                        "情報源ごとに意見が違う場合はその違いも指摘しながら、"
                        "ユーザーの質問に日本語で分かりやすく、長くなりすぎない程度に答えてください。"
                    )
                    conversation.append({"role": "user", "content": follow_up})
                    conversation = self.trim_history(conversation)
                    final_reply = self.ollama_chat(conversation)
                    print(f"AI(final): {final_reply}")

                conversation.append({"role": "assistant", "content": final_reply})
                conversation = self.trim_history(conversation)

                disp, spoken = self.filter_text(final_reply)
                self.gui_queue.put(("BOT", disp))

                wav, sr = self.voicevox_tts(spoken)
                self.play_audio(wav, sr)

        except KeyboardInterrupt:
            print("\n終了します。")
        except Exception as e:
            print(f"Error in main loop: {e}")

def main():
    q = queue.Queue()
    gui = ChatGUI(q)
    assistant = VoiceAssistant(q)
    
    t = threading.Thread(target=assistant.run, daemon=True)
    t.start()
    
    gui.start()

if __name__ == "__main__":
    main()