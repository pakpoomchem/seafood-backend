import io
import requests
from fastapi import FastAPI, Header, HTTPException, Request
from PIL import Image
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, ImageMessage, TextSendMessage
from ultralytics import YOLO

app = FastAPI()

# =========================================================
# 🔴 [จุดสำคัญ] ก๊อปปี้คีย์จาก LINE และ Google Apps Script มาวางตรงนี้
# =========================================================
LINE_CHANNEL_SECRET = 38cc74f555e01ecab2d2a0e83b7cd214
LINE_CHANNEL_ACCESS_TOKEN =B97SqWkkinCQRMZAMNuBOTnjPn8Tn/0hJjTnNEAmHpX0GOQ5wtF6H4wNfHh3CTXO0aVGEetVLT7nUPsEQWPG4ORcycvbyUxYteZ0x2A+ABtkTpBNtF1QCGs0yzR75dcBcuG9stKCMFjCYNG239rKvgdB04t89/1O/w1cDnyilFU=
GAS_WEBAPP_URL = https://script.google.com/macros/s/AKfycbyBO7G5yz8S5fyx4fLs35BSWpz_yNpx9dbi1YdwuAE4-gdtY_2Z5b7Az7WGwJaC7rQ9RQ/exec
# =========================================================

# โหลดบอตและโมเดล ONNX
line_bot_api = LineBotApi(LINE_CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(LINE_CHANNEL_SECRET)

model_fish = YOLO("models/fish_best.onnx", task="detect")
model_shrimp = YOLO("models/shrimp_best.onnx", task="detect")

@app.get("/")
def home():
    return {"status": "Server is running perfectly!"}

@app.post("/callback")
async def callback(request: Request, x_line_signature: str = Header(None)):
    body = await request.body()
    try:
        handler.handle(body.decode("utf-8"), x_line_signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    return "OK"

@handler.add(MessageEvent, message=ImageMessage)
def handle_image(event):
    user_id = event.source.user_id
    message_id = event.message.id

    # 1. ดึงไฟล์รูปภาพที่ผู้ใช้ส่งมาจาก LINE
    message_content = line_bot_api.get_message_content(message_id)
    image_bytes = io.BytesIO(message_content.content)
    img = Image.open(image_bytes)

    # 2. ส่งรูปให้ทั้ง 2 โมเดลช่วยกันตรวจ
    results_fish = model_fish(img)
    results_shrimp = model_shrimp(img)

    item_type = None
    freshness_status = None
    recommendation = ""
    max_confidence = 0.0

    # 2.1 เช็กผลลัพธ์จากโมเดลปลา
    if len(results_fish[0].boxes) > 0:
        box = results_fish[0].boxes[0]
        conf = float(box.conf[0])
        cls_id = int(box.cls[0])
        label_name = results_fish[0].names[cls_id]

        if conf > max_confidence:
            max_confidence = conf
            item_type = "ปลา"
            if "fresh" in label_name.lower():
                freshness_status = "สดใหม่ 🟢"
                recommendation = "ปลามีความสดคุณภาพดี สามารถเลือกซื้อและนำไปประกอบอาหารได้ทันทีครับ"
            else:
                freshness_status = "ไม่สด / เสื่อมสภาพ 🔴"
                recommendation = "ปลาเริ่มมีการเสื่อมสภาพ ตาไม่ใสหรือเนื้อเริ่มนิ่ม ไม่แนะนำให้เลือกซื้อครับ"

    # 2.2 เช็กผลลัพธ์จากโมเดลกุ้ง
    if len(results_shrimp[0].boxes) > 0:
        box = results_shrimp[0].boxes[0]
        conf = float(box.conf[0])
        cls_id = int(box.cls[0])
        label_name = results_shrimp[0].names[cls_id]

        if conf > max_confidence:
            max_confidence = conf
            item_type = "กุ้ง"
            if "fresh" in label_name.lower() and "not" not in label_name.lower():
                freshness_status = "สดใหม่ 🟢"
                recommendation = "กุ้งมีความสด หัวไม่หลุด เปลือกแข็งใส เหมาะแก่การบริโภคครับ"
            else:
                freshness_status = "ไม่สด / เสื่อมสภาพ 🔴"
                recommendation = "กุ้งเริ่มมีกลิ่นคาวแรงหรือเนื้อนิ่มเปื่อย ควรหลีกเลี่ยงการเลือกซื้อครับ"

    # 3. สร้างข้อความตอบกลับหาผู้ใช้
    if item_type is None:
        reply_text = (
            "❓ ไม่พบสัตว์น้ำในภาพถ่าย\n\n"
            "ระบบไม่สามารถระบุปลาหรือกุ้งในรูปภาพได้ "
            "กรุณาถ่ายภาพปลาหรือกุ้งให้ชัดเจนในระยะใกล้แล้วส่งใหม่อีกครั้งครับ"
        )
    else:
        conf_percent = f"{max_confidence * 100:.1f}%"
        reply_text = (
            f"🔍 **ผลการตรวจคัดกรองความสดอาหารทะเล**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 **ประเภทวัตถุดิบ:** {item_type}\n"
            f"📊 **ระดับความสด:** {freshness_status}\n"
            f"🎯 **ความเชื่อมั่นโมเดล:** {conf_percent}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"💡 **คำแนะนำ:**\n{recommendation}"
        )

        # 4. ยิงข้อมูลไปหา Google Apps Script เพื่อลง Google Sheets
        try:
            requests.post(
                GAS_WEBAPP_URL,
                json={
                    "userId": user_id,
                    "itemType": item_type,
                    "freshnessStatus": freshness_status,
                    "confidence": conf_percent,
                    "recommendation": recommendation,
                },
                timeout=4,
            )
        except Exception as err:
            print(f"เกิดข้อผิดพลาดในการส่งข้อมูลไป GAS: {err}")

    # 5. ตอบกลับผู้ใช้ใน LINE
    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=reply_text))