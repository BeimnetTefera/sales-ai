import glob, subprocess, re, imageio_ffmpeg
F = imageio_ffmpeg.get_ffmpeg_exe()
S = ["intro","journey","intent","safety","multi","recovery","lead","results"]
files = [glob.glob(f"video/{s}/*.webm")[0] for s in S]
def dur(f):
    o = subprocess.run([F,"-i",f,"-f","null","-"],capture_output=True,text=True).stderr
    h,m,s = re.findall(r"time=(\d+):(\d+):([\d.]+)",o)[-1]; return int(h)*3600+int(m)*60+float(s)
d = [dur(f) for f in files]
speed = max(1.0, sum(d)/585)
filt = "".join(f"[{i}:v]setpts=(PTS-STARTPTS)/{speed},fps=20,scale=1280:720[v{i}];" for i in range(len(S))) + "".join(f"[v{i}]" for i in range(len(S))) + f"concat=n={len(S)}:v=1:a=0[out]"
out = "/mnt/c/Users/beimn/OneDrive/Desktop/TRP/persistent-agent/evals/team_eval_2026-12-25/team_evaluation.mp4"
subprocess.run([F,"-y","-loglevel","error",*sum((["-i",f] for f in files),[]),"-filter_complex",filt,"-map","[out]","-c:v","libx264","-pix_fmt","yuv420p","-crf","26","-preset","medium",out],check=True)
t = 0; starts = []
for s,x in zip(S,d):
    starts.append((s, f"{int(t//60)}:{int(t%60):02d}")); t += x/speed
print("speed", round(speed,2), "length", f"{int(t//60)}:{int(t%60):02d}", starts)
import os; os.makedirs("frames", exist_ok=True)
for k in range(1,25):
    at = t*k/25
    subprocess.run([F,"-y","-loglevel","error","-ss",str(at),"-i",out,"-frames:v","1","-vf","scale=426:240",f"frames/{k:02d}.png"],check=True)
subprocess.run([F,"-y","-loglevel","error","-framerate","1","-i","frames/%02d.png","-vf","tile=3x8","-frames:v","1","sheet.png"],check=True)
