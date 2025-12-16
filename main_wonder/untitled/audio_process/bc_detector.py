import time
import torch
import librosa
import torchaudio
import numpy as np
import torch.nn as nn

import glob

try :
    from bcresnet import BCResNets
except :
    from .bcresnet import BCResNets

try :
    from utils import LogMel
except :
    from .utils import LogMel

CKPT_PATH = '/home/hdc/new_wonder/untitled/audio_process/trigger_ckpt/bcresnet_v1.2.0.pt'
TAU = 8

class WakeWordDetector:
    def __init__(self, sampling_rate=16000, threshold=0.7, device='cpu'):
        self.device = device
        if device is None:
            self.device = torch.device('cuda' if torch.cuda.is_available() else "cpu")
        print(f"Device: {self.device}")
        self.sampling_rate = sampling_rate
        self.threshold = threshold
        self.logmel = LogMel(device=self.device)
        
        self.load_model()

    def load_model(self):
        ckpt_dict = torch.load(CKPT_PATH, map_location=self.device, weights_only=False)
        self.model = BCResNets(base_c = TAU * 8, num_classes=2).to(self.device)
        self.model.load_state_dict(ckpt_dict['model'], strict=True)
        self.model.eval()

    def detect(self, wav_path):
        start_time = time.time()
        # waveform = torch.tensor(librosa.load(wav_path, sr=self.sampling_rate)[0]).float().reshape(1, -1).to(self.device)
        waveform, sr = torchaudio.load(wav_path)
        
        # if sr == 16000 :
        #     resample = torchaudio.transforms.Resample(orig_freq=16000, new_freq=8000)
        #     waveform = resample(waveform)
        #     sr = 8000
        
        inputs = self.logmel(waveform).unsqueeze(0)
        with torch.no_grad():
            outputs = self.model(inputs)
            outputs = torch.softmax(outputs, dim=-1)
            
        logits = outputs[0].squeeze()
        prediction = logits.argmax(-1).item()

        end_time = time.time()
        print(f"Execution Time: {end_time-start_time}")
        return logits.max(-1).values.item(), prediction
    
if __name__ == '__main__':
    wav_path = '/Users/gimjang-yeon/Desktop/H1_trigger/wonder119.wav'
    detector = WakeWordDetector()
    detector.load_model()
    score, detected = detector.detect(wav_path)

    print(score, detected)