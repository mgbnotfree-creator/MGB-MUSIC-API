<div align="center">

<!-- 3D Neon Gradient Wave Hero Banner -->
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0B0F19,45:3B0764,100:EC4899&height=230&section=header&text=MGB%20MUSIC%20API&fontSize=64&fontColor=FFFFFF&stroke=38BDF8&strokeWidth=2&fontAlignY=38&desc=Multi-Tenant%20Music%20Bot%20API%20%26%20Auto%20Key%20Provisioning%20Engine&descAlignY=62&descSize=17&animation=fadeIn" width="100%" alt="MGB Music API Banner"/>

<!-- Stylized Unicode Brand Title -->
<h1>╰┈ᴹᴳᴮ┈➤ ᴍᴜꜱɪᴄ ʙᴏᴛ ᴀᴘɪ ᴘʟᴀᴛꜰᴏʀᴍ</h1>

<!-- Futuristic 3D-Vibe Animated Typing Header -->
<a href="https://t.me/mgb_not_free_coder">
  <img src="https://readme-typing-svg.demolab.com?font=Orbitron&weight=700&size=20&duration=2800&pause=900&color=38BDF8&center=true&vCenter=true&width=720&lines=HIGH-SPEED+FASTAPI+MUSIC+BOT+BACKEND;AUTO+CLIENT+%26+RESELLER+API+KEY+ENGINE;SMART+TTL+CACHE+%2B+UTC+DAILY+QUOTA+RESET;READY+FOR+RENDER+%26+DOCKER+24%2F7+DEPLOY" alt="Animated Typing Tagline"/>
</a>

<br/><br/>

<!-- 3D Elevated Tech Stack Badges -->
<p>
  <img src="https://img.shields.io/badge/Python-3.11.9-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python"/>
  <img src="https://img.shields.io/badge/FastAPI-v3.0-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/Pyrofork-Async_Bot-2CA5E0?style=for-the-badge&logo=telegram&logoColor=white" alt="Pyrofork"/>
  <img src="https://img.shields.io/badge/MongoDB-Atlas-47A248?style=for-the-badge&logo=mongodb&logoColor=white" alt="MongoDB"/>
  <img src="https://img.shields.io/badge/YouTube-Data_API_v3-FF0000?style=for-the-badge&logo=youtube&logoColor=white" alt="YouTube API"/>
  <img src="https://img.shields.io/badge/Deploy-Render_%7C_Docker-46E3B7?style=for-the-badge&logo=render&logoColor=0B0F19" alt="Render"/>
</p>

<!-- Quick Action Buttons -->
<p>
  <a href="https://t.me/mgb_not_free_coder">
    <img src="https://img.shields.io/badge/✦_ᴄᴏᴍᴍᴜɴɪᴛʏ_ɢʀᴏᴜᴘ-111827?style=for-the-badge&logo=telegram&logoColor=38BDF8" alt="Community"/>
  </a>
  <a href="https://t.me/MGB_SUPPROT_GROUP">
    <img src="https://img.shields.io/badge/✦_ꜱᴜᴘᴘᴏʀᴛ_ᴄʜᴀɴɴᴇʟ-111827?style=for-the-badge&logo=telegram&logoColor=EC4899" alt="Support"/>
  </a>
  <a href="https://t.me/MGB_NOT_FREE">
    <img src="https://img.shields.io/badge/✦_ᴅᴇᴠᴇʟᴏᴘᴇʀ-MGB_NOT_FREE-3B0764?style=for-the-badge&logo=github&logoColor=white" alt="Developer"/>
  </a>
</p>

</div>

---

## ✦ ꜱʏꜱᴛᴇᴍ ᴀʀᴄʜɪᴛᴇᴄᴛᴜʀᴇ

```mermaid
flowchart LR
    A["🎵 Any Telegram Music Bot<br/>(mgb_client.py / HTTP)"] -->|"X-API-Key Header"| B["⚡ MGB FastAPI Server<br/>(api_server.py)"]
    C["👑 Users & Resellers<br/>(Telegram)"] -->|"Commands & Buttons"| D["🤖 MGB API Manager Bot<br/>(manager_bot.py)"]
    B -->|"Smart TTL Cache"| E["📺 YouTube Data API v3"]
    B -->|"Authorized Stream"| F["☁️ Media CDN / Server"]
    B <-->|"Atomic Quota & Keys"| G[("🍃 MongoDB Atlas")]
    D <-->|"Auto Key Provisioning"| G

    style A fill:#1E293B,stroke:#38BDF8,stroke-width:2px,color:#F8FAFC
    style B fill:#3B0764,stroke:#EC4899,stroke-width:2px,color:#FFFFFF
    style C fill:#1E293B,stroke:#A855F7,stroke-width:2px,color:#F8FAFC
    style D fill:#0F172A,stroke:#38BDF8,stroke-width:2px,color:#F8FAFC
    style E fill:#450A0A,stroke:#EF4444,stroke-width:2px,color:#FEE2E2
    style F fill:#064E3B,stroke:#10B981,stroke-width:2px,color:#D1FAE5
    style G fill:#14532D,stroke:#4ADE80,stroke-width:2px,color:#DCFCE7

⚡ ᴄᴏʀᴇ ꜰᴇᴀᴛᴜʀᴇꜱ
<table>
<tr>
<td width="50%" valign="top">
<h3>🚀 ᴍᴜʟᴛɪ-ᴛᴇɴᴀɴᴛ ᴍᴜꜱɪᴄ ᴀᴘɪ</h3>
<ul>
<li>YouTube Data API v3 par fast song/video search.</li>
<li>Track duration (<code>MM:SS</code> + seconds), views, aur HD thumbnails.</li>
<li>Authorized media CDN stream payload (<code>audio</code> / <code>video</code>).</li>
<li>Built-in <b>LRU + TTL Cache</b> jo YouTube daily quota bachata hai.</li>
</ul>
</td>
<td width="50%" valign="top">
<h3>🔑 ᴀᴜᴛᴏ ᴄʟɪᴇɴᴛ & ʀᴇꜱᴇʟʟᴇʀ ᴋᴇʏꜱ</h3>
<ul>
<li>Har user ko <code>/start</code> par instant <b>MASTER</b> key milti hai.</li>
<li>Alag-alag clients/bots ke liye automatic separate <b>CLIENT</b> keys.</li>
<li>Per-key daily request limit, validity expiry, aur <code>00:00 UTC</code> auto-reset.</li>
<li>Instant <b>Revoke</b>, <b>Rotate</b>, aur Owner Admin controls.</li>
</ul>
</td>
</tr>
</table>
🔌 ᴀᴘɪ ᴇɴᴅᴘᴏɪɴᴛꜱ (ᴠ1)
Authentication: Har protected request mein X-API-Key: YOUR_KEY header ya ?api_key=YOUR_KEY query parameter bhejein.

🔌 ᴀᴘɪ ᴇɴᴅᴘᴏɪɴᴛꜱ (ᴠ1)
Authentication: Har protected request mein X-API-Key: YOUR_KEY header ya ?api_key=YOUR_KEY query parameter bhejein.
