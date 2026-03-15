import os
import requests
from bs4 import BeautifulSoup

# 目标网址（示例：某个服装穿搭网站）
url = "https://www.vogue.com.cn/fashion/"

# 保存目录
save_dir = "../data/pictures"
os.makedirs(save_dir, exist_ok=True)

# 请求网页
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
}
response = requests.get(url, headers=headers)
soup = BeautifulSoup(response.text, "html.parser")

# 找到所有图片标签
img_tags = soup.find_all("img")

count = 0
for img in img_tags:
    img_url = img.get("src")
    if not img_url:
        continue

    # 如果是相对路径，拼接完整 URL
    if img_url.startswith("//"):
        img_url = "https:" + img_url
    elif img_url.startswith("/"):
        img_url = url.rstrip("/") + img_url

    try:
        img_data = requests.get(img_url, headers=headers).content
        file_name = os.path.join(save_dir, f"fashion_{count + 1}.jpg")
        with open(file_name, "wb") as f:
            f.write(img_data)
        count += 1
        print(f"下载第 {count} 张: {file_name}")
        if count >= 20:  # 限制下载数量
            break
    except Exception as e:
        print(f"下载失败: {e}")

print("下载完成！")
