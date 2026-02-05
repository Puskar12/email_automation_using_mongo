from flask import Flask, render_template, request, redirect
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
from pymongo import MongoClient
from bson import ObjectId
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv
load_dotenv()


app = Flask(__name__)

client = MongoClient(os.getenv("MONGO_URI"))
db = client["emailAutomation"]
users_collection = db["users"]


# app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///emailAutomation.db"
# app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# db = SQLAlchemy(app)

# class Users(db.Model):
#   id=db.Column(db.Integer, primary_key=True)
#   email=db.Column(db.String(100), nullable=False)
#   name=db.Column(db.String(100), nullable=False)
#   subject=db.Column(db.String(200), nullable=False)
#   message=db.Column(db.String(800), nullable=False)
#   noOfEmailsSend=db.Column(db.Integer, default=0)
#   dateCreated = db.Column(db.DateTime, default=datetime.now)
#   lastSend = db.Column(db.DateTime, default=datetime.now)
#   group=db.Column(db.String(15), nullable=False)
  

#   def __repr__(self) -> str:
#      return f"{self.email} created at {self.dateCreated} "

def send_email_raw(to_email, subject, template, data):
    try:
        msg = MIMEMultipart("alternative")
        msg["From"] = os.getenv("EMAIL_USER")
        msg["To"] = to_email
        msg["Subject"] = subject

        html_body = render_template(template, **data)
        msg.attach(MIMEText(html_body, "html"))

        server = smtplib.SMTP("smtp.gmail.com", 587, timeout=10)
        server.starttls()
        server.login(os.getenv("EMAIL_USER"), os.getenv("EMAIL_PASS"))
        server.sendmail(os.getenv("EMAIL_USER"), to_email, msg.as_string())
        server.quit()

    except Exception as e:
        print("SMTP ERROR:", e)


def send_email(user):
    users_collection.update_one(
        {"_id": user["_id"]},
        {
            "$inc": {"noOfEmailsSend": 1},
            "$set": {"lastSend": datetime.now()}
        }
    )

    send_email_raw(
        user["email"],
        user["subject"],
        "email.html",
        {
            "name": user["name"],
            "message": user["message"],
            "sender": "Backend Team"
        }
    )

@app.route("/emailForm")
def emailForm():
  return  render_template("emailAutomationForm.html", active="emailForm")

@app.route("/", methods=["GET", "POST"])
def dashboard():
    if request.method == "POST":
        name = request.form["name"]
        toEmail = request.form["email"]
        subject = request.form["subject"]
        message = request.form["message"]
        group = request.form["group"]

        user_exist = users_collection.find_one({"email": toEmail}) is not None
        if user_exist:
            return render_template("showerror.html", error_message="Email already exists")

        users_collection.insert_one({
            "name": name,
            "email": toEmail,
            "subject": subject,
            "message": message,
            "group": group,
            "noOfEmailsSend": 0,
            "dateCreated": datetime.now(),
            "lastSend": datetime.now()
        })

        return redirect("/")

    all_users = list(users_collection.find())

    total_users = users_collection.count_documents({})
    total_emails_send = sum(u.get("noOfEmailsSend", 0) for u in all_users)

    return render_template(
        "dashboard.html",
        allUser=all_users,
        active="home",
        users=total_users,
        emails=total_emails_send
    )

@app.route('/details/<id>')
def user_details(id):
    user = users_collection.find_one({"_id": ObjectId(id)})
    return render_template("userCard.html", user=user)


@app.route('/delete/<id>')
def delete_user(id):
    users_collection.delete_one({"_id": ObjectId(id)})
    return redirect("/")


@app.route('/emailForm-edit/<id>', methods=['GET', 'POST'])
def update_user(id):
    if request.method == "POST":
        users_collection.update_one(
            {"_id": ObjectId(id)},
            {"$set": {
                "name": request.form["name"],
                "email": request.form["email"],
                "subject": request.form["subject"],
                "message": request.form["message"],
                "group": request.form["group"]
            }}
        )
        return redirect("/")

    user = users_collection.find_one({"_id": ObjectId(id)})
    return render_template("emailAutomationForm.html", user=user)


@app.route("/start")
def start_scheduler():
    global scheduler
    if scheduler and scheduler.running:
        return render_template('showerror.html', error_message="Scheduler already running")

    create_scheduler()
    return redirect("/")


@app.route("/stop")
def stop_scheduler():
    global scheduler
    if not scheduler or not scheduler.running:
        return render_template('showerror.html', error_message="Scheduler already stopped")

    scheduler.shutdown()
    scheduler = None
    return redirect("/")
 

@app.route("/status")
def scheduler_status():
    return {"running": scheduler.running if scheduler else False}



def job():
    with app.app_context():
        all_users = list(users_collection.find())
        now = datetime.now()

        for user in all_users:
            if not user.get("lastSend"):
                continue

            diff = now - user["lastSend"]

            if user["group"].lower() == "student":
                if user["noOfEmailsSend"] <= 3 and diff >= timedelta(minutes=1):
                    send_email(user)
                elif user["noOfEmailsSend"] > 3 and diff >= timedelta(minutes=5):
                    send_email(user)

            elif user["group"].lower() == "teacher":
                if user["noOfEmailsSend"] <= 2:
                    send_email(user)


scheduler = None

def create_scheduler():
    global scheduler
    scheduler = BackgroundScheduler()
    scheduler.add_job(job, 'interval', seconds=20, id="email_scheduler")
    scheduler.start()

# scheduler.add_job(job, 'interval', seconds=20, id="email_scheduler")

if __name__ == "__main__":
    create_scheduler()
    app.run()