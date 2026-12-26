import glob,subprocess,re,imageio_ffmpeg
F=imageio_ffmpeg.get_ffmpeg_exe(); S=["slides1","journey","cancel","change","strangers","disk","long","slides2"]; fs=[glob.glob(f"vid/{s}/*.webm")[0] for s in S]
f="".join(f"[{i}:v]setpts=PTS-STARTPTS,fps=15,scale=1280:720[v{i}];" for i in range(8))+"".join(f"[v{i}]" for i in range(8))+"concat=n=8:v=1:a=0[o]"
subprocess.run([F,"-y","-loglevel","error",*sum((["-i",x] for x in fs),[]),"-filter_complex",f,"-map","[o]","-c:v","libx264","-pix_fmt","yuv420p","-crf","25","-preset","veryfast","walkthrough.mp4"],check=True)
t=0
for s,x in zip(S,fs):
    o=subprocess.run([F,"-i",x,"-f","null","-"],capture_output=True,text=True).stderr; h,m,c=re.findall(r"time=(\d+):(\d+):([\d.]+)",o)[-1]; print(f"{int(t//60)}:{int(t%60):02d}",s); t+=int(m)*60+float(c)
print("total",f"{int(t//60)}:{int(t%60):02d}")
