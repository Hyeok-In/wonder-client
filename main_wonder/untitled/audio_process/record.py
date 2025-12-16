import subprocess

class AudioRecorder:
    def __init__(self, device, sample_rate=16000, channels=1, format="S16_LE", frame_size=640):
        self.device = device
        self.sample_rate = sample_rate
        self.channels = channels
        self.format = format
        self.frame_size = frame_size 
        self.process = None

    def start_recording(self, callback):

        command = [
            "arecord",
            "-f", self.format,
            "-r", str(self.sample_rate),
            "-t", "raw",
            "-D", f"plughw:{self.device},0",
            "-c", str(self.channels)
        ]
        self.process = subprocess.Popen(command, stdout=subprocess.PIPE)

        try:
            while True:
                if self.process is None:
                    break
                data = self.process.stdout.read(self.frame_size)
                if not data:
                    break
                callback(data)
        except KeyboardInterrupt:
            print("Recording stopped by user.")
        finally:
            self.stop_recording()

    def stop_recording(self):

        if self.process:
            self.process.terminate()
            self.process = None