import os
from kokoro_onnx import Kokoro
import soundfile as sf

def generate_samples():
    print("Initializing Kokoro TTS...")
    kokoro = Kokoro("assets/kokoro-v1.0.onnx", "assets/voices-v1.0.bin")
    voices = list(kokoro.get_voices())
    
    output_dir = "output/voice_samples"
    os.makedirs(output_dir, exist_ok=True)
    
    sample_text = "Welcome to Ancient Mindset Lab. Master your mind with timeless Stoic wisdom."
    
    print(f"Generating samples for {len(voices)} voices...")
    for i, voice in enumerate(voices, 1):
        output_path = os.path.join(output_dir, f"{voice}.wav")
        try:
            samples, sample_rate = kokoro.create(
                sample_text,
                voice=voice,
                speed=1.0,
                lang="en-us" if voice.startswith(('a', 'b', 'e', 'h', 'i', 'p')) else "en-us"
            )
            sf.write(output_path, samples, sample_rate)
            print(f"[{i}/{len(voices)}] Generated: {voice}.wav")
        except Exception as e:
            print(f"[{i}/{len(voices)}] Failed for {voice}: {e}")
            
    print(f"\nAll available voice samples saved to {output_dir}/")

if __name__ == "__main__":
    generate_samples()
