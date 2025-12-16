from typing import List, Tuple
import torch
import torch.nn as nn
import torchaudio
import numpy as np
import librosa
import logging
logger = logging.getLogger()
class WakeWordClassifier(nn.Module):
    def __init__(self, input_dim, hidden_dim=256):
        super(WakeWordClassifier, self).__init__()
        self.fc = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(hidden_dim, 1),
            nn.Sigmoid()
        )
    
    def forward(self, x):
        return self.fc(x)

class WakeWordDetector:
    def __init__(self, classifier_path="wake_word_classifier_w2v10.pth", sample_rate=16000, threshold=0.6, device=None):

        if device is None:
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.device = device
        self.sample_rate = sample_rate
        self.threshold = threshold

        bundle = torchaudio.pipelines.WAV2VEC2_BASE
        self.wav2vec_model = bundle.get_model().to(self.device)
        self.wav2vec_model.eval()

        dummy_audio = torch.randn(1, self.sample_rate).to(self.device)
        with torch.no_grad():
            features, _ = self.wav2vec_model(dummy_audio)
            features = features.mean(dim=1)
        input_dim = features.size(-1)

        self.classifier = WakeWordClassifier(input_dim=input_dim).to(self.device)
        self.classifier.load_state_dict(torch.load(classifier_path, map_location=self.device))
        self.classifier.eval()

    def detect_batch(self, wav_file_paths: List[str]) -> List[Tuple[float, bool]]:
        audio_batch = []

        for path in wav_file_paths:
            audio, _ = librosa.load(path, sr=self.sample_rate)
            if len(audio) > self.sample_rate:
                audio = audio[:self.sample_rate]
            else:
                audio = np.pad(audio, (0, self.sample_rate - len(audio)), mode="constant")
            audio_tensor = torch.from_numpy(audio).float()
            audio_batch.append(audio_tensor)

        batch_tensor = torch.stack(audio_batch).to(self.device) 

        with torch.no_grad():
            features, _ = self.wav2vec_model(batch_tensor)  
            features = features.mean(dim=1)               
            scores = self.classifier(features).squeeze(-1) 
            scores = scores.cpu().numpy()

        results = []
        for score in scores:
            detected = score >= self.threshold
            results.append((float(score), detected))

        return results

    def detect(self, wav_file_path):

        audio, sr = librosa.load(wav_file_path, sr=self.sample_rate)
        max_len = self.sample_rate
        if len(audio) > max_len:
            audio = audio[:max_len]
        else:
            audio = np.pad(audio, (0, max_len - len(audio)), mode="constant")
        
        audio_tensor = torch.from_numpy(audio).float().unsqueeze(0).to(self.device)
        
        with torch.no_grad():

            features, _ = self.wav2vec_model(audio_tensor)
            features = features.mean(dim=1)
            score = self.classifier(features).squeeze(-1).item()
            logger.info(f"score : {score}")
        
        detected = score >= self.threshold
        return score, detected

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python wake_word.py <wav_file_path>")
        sys.exit(1)
    wav_file = sys.argv[1]
    detector = WakeWordDetector()
    score, detected = detector.detect(wav_file)
    print(f"Wake Word Score: {score:.4f}")
    if detected:
        print("Wake word detected!")
    else:
        print("Wake word not detected!")