import wave
import webrtcvad
import logging
import time
import os

logger = logging.getLogger()
class Audio_data_processing:
    def __init__(self, save_path, channels=1, sampwidth=2, sample_rate=16000,
                 count_limits=30, mode=3, on_save_callback=None):
        self.channels = channels
        self.sampwidth = sampwidth
        self.sample_rate = sample_rate
        self.count_limits = count_limits  
        self.mode = mode
        self.silent_count = 0
        self.vad = webrtcvad.Vad()
        self.vad.set_mode(self.mode)
        self.frames = []  
        self.save_path = save_path
        self.on_save_callback = on_save_callback  

    def save_frames(self):
        if not self.frames:
            return

        total_bytes = sum(len(frame) for frame in self.frames)
        total_samples = total_bytes / (self.channels * self.sampwidth)
        duration_seconds = total_samples / self.sample_rate

        if duration_seconds < 0.4:
            # print(f"\nRecording duration ({duration_seconds:.3f}'s is less than 0.5's. Skipping save.")
            self.frames = []
            self.silent_count = 0
            return

        with wave.open(self.save_path, 'wb') as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.sampwidth)
            wf.setframerate(self.sample_rate)
            wf.writeframes(b''.join(self.frames))
        # log_wav_time = time.strftime("%Y-%m-%d_%H-%M-%S")
        # log_wav = f"/home/hdc/re_H1/log/file/{log_wav_time}.wav"
        # with wave.open(log_wav, 'wb') as wf:
        #     wf.setnchannels(self.channels)
        #     wf.setsampwidth(self.sampwidth)
        #     wf.setframerate(self.sample_rate)
        #     wf.writeframes(b''.join(self.frames))

        print(f"\nSaved frames to {self.save_path}                ")
        if self.on_save_callback is not None:
            self.on_save_callback(self.save_path)
        self.frames = []

    def vad_counter(self, data):
        self.frames.append(data)
        is_speech = self.vad.is_speech(data, self.sample_rate)
        logger.debug("vad detected")

        if not is_speech:
            self.silent_count += 1
            logger.debug("silent detected")
            print(f"Silent frame detected ({self.silent_count}/{self.count_limits}){' ' * 10}",
                  end='\r', flush=True)
            if self.silent_count >= self.count_limits:
                self.save_frames()
                logger.debug("save wav")
                self.silent_count = 0
        else:
            print("Speech detected                              ", end='\r', flush=True)
            self.silent_count = 0
