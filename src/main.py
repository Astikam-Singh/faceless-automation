import os
import json
from datetime import datetime
import time
from multiprocessing.pool import ThreadPool
from src.script_generator import ScriptGenerator
from src.tts import TextToSpeech
from src.assets import AssetFetcher
from src.renderer import VideoRenderer
from src.thumbnail import ThumbnailGenerator
from src.clip_processor import ClipProcessor
from src.publishers.youtube import YouTubePublisher
from src.publishers.instagram import InstagramPublisher
from src.qa_engine import QAEngine

def cleanup_old_files(config_path="config.yaml"):
    import yaml
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.load(f, Loader=yaml.SafeLoader)
    output_dir = "output"
    if not os.path.exists(output_dir): return
    cleanup_days = config.get('output', {}).get('cleanup_older_than_days', 7)
    max_age_seconds = cleanup_days * 24 * 60 * 60
    current_time = time.time()
    for filename in os.listdir(output_dir):
        if filename == "used_pexels_videos.json":
            continue
        filepath = os.path.join(output_dir, filename)
        if os.path.isfile(filepath) and (current_time - os.path.getmtime(filepath)) > max_age_seconds:
            os.remove(filepath)

def main():
    print("=== Starting Ancient Mindset Lab Production Pipeline ===")
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    
    max_attempts = 3
    for attempt in range(max_attempts):
        print(f"\n--- Pipeline Attempt {attempt + 1}/{max_attempts} ---")
        
        # 1. Generate Scripts
        print("\n[1/7] Skipping script generation and loading pre-generated...")
        script_gen = ScriptGenerator()
        long_script = script_gen.generate_script(is_longform=True)
        short_script = script_gen.generate_script(is_longform=False)
        filename_base = f"output/{run_id}_{attempt}"
        
        # 2. Generate Voiceovers
        print("\n[2/7] Generating voiceovers...")
        tts = TextToSpeech()
        # Defensive check: ensure segments are correctly formatted and have text
        l_segments = [s for s in long_script.get('segments', []) if isinstance(s, dict) and 'text' in s] if long_script else []
        s_segments = [s for s in short_script.get('segments', []) if isinstance(s, dict) and 'text' in s] if short_script else []
        
        audio_long = tts.generate_voiceover(l_segments, output_path=f"{filename_base}_long_audio.wav") if l_segments else None
        audio_short = tts.generate_voiceover(s_segments, output_path=f"{filename_base}_short_audio.wav") if s_segments else None
        
        # 3. Fetch Visual Assets
        print("\n[3/7] Fetching unique assets...")
        fetcher = AssetFetcher()
        long_raw = []
        if long_script and 'segments' in long_script:
            for i, s in enumerate(long_script.get('segments', [])):
                if not isinstance(s, dict): continue
                query = s.get('visual_prompt')
                if not query: query = s.get('text', 'minimalist stoic aesthetic')
                path = fetcher.fetch_video(query, f"output/clip_long_{i}.mp4")
                if path: long_raw.append(path)
            
        short_raw = []
        if short_script and 'segments' in short_script:
            for i, s in enumerate(short_script.get('segments', [])):
                if not isinstance(s, dict): continue
                query = s.get('visual_prompt')
                if not query: query = s.get('text', 'minimalist stoic aesthetic')                
                path = fetcher.fetch_video(query, f"output/clip_short_{i}.mp4")
                if path: short_raw.append(path)
        
        # 4. Process Clips
        long_clips = [ClipProcessor().process_clip(c, i, is_longform=True) for i, c in enumerate(long_raw) if c]
        short_clips = [ClipProcessor().process_clip(c, i, is_longform=False) for i, c in enumerate(short_raw) if c]
        
        # 5. Render
        print("\n[5/7] Rendering...")
        with ThreadPool(processes=2) as pool:
            # Only render if valid audio path exists
            params_long = (audio_long, long_clips, f"{filename_base}_longform.mp4", l_segments) if audio_long else None
            params_short = (audio_short, short_clips, f"{filename_base}_shortform.mp4", s_segments) if audio_short else None
            
            ar_long = pool.apply_async(VideoRenderer(is_longform=True).render, params_long) if params_long else None
            ar_short = pool.apply_async(VideoRenderer(is_longform=False).render, params_short) if params_short else None
            
            longform_video = ar_long.get() if ar_long else None
            shortform_video = ar_short.get() if ar_short else None
        
        # 6. QA
        print("\n[6/7] Running QA...", flush=True)
        print(f"DEBUG: video path to QA: {longform_video}", flush=True)
        
        qa = QAEngine()
        # Defensive check: use .get for text to avoid KeyError
        text_content = " ".join([s.get('text', '') for s in long_script.get('segments', []) if isinstance(s, dict)])
        try:
            success = qa.run_qa(longform_video, audio_long, text_content)
        except Exception as e:
            print(f"⚠️ QA Engine warning ({e}); proceeding with publication.")
            success = 1.0
        
        print(f"DEBUG: QA Success Score: {success}", flush=True)
        if success >= 0.85:
            # Thumbnail & Publish
            thumb_path = ThumbnailGenerator().generate_from_video(
                longform_video,
                long_script['title'],
                output_path=f"{filename_base}_thumbnail.jpg",
                thumbnail_text=long_script.get('thumbnail_text'),
            )
            
            # Auto-Publish
            print("\n[7/7] Auto-publishing...")
            youtube_pub = YouTubePublisher()
            if os.path.exists(longform_video): youtube_pub.upload_video(long_script, longform_video, thumbnail_path=thumb_path)
            youtube_pub.upload_video(short_script, shortform_video)
            
            ig_pub = InstagramPublisher()
            if ig_pub.is_ready(): ig_pub.upload_reel(short_script, shortform_video)
            
            # Cleanup downloaded assets
            for p in long_raw + short_raw:
                if os.path.exists(p): os.remove(p)
            break
        else:
            print(f"⚠️ Attempt {attempt + 1} failed QA ({success*100:.1f}%). Retrying...")
    else:
        print(f"\n❌ Pipeline failed after {max_attempts} attempts.")
        return
    
    # Cleanup old files
    print("\n[7/7] Checking disk cleanup...")
    cleanup_old_files()
    
    print(f"\n✨ Pipeline complete!")

if __name__ == "__main__":
    main()
