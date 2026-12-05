## Promptify is an AI-powered web application that helps users create better AI prompts. Simply enter an idea, choose a category, and let AI turn it into a clear and useful prompt.

## Features ->
User Authentication – Register, log in, and reset your password.
Build Prompt – Turn simple ideas into ready-to-use AI prompts.
Improve Prompt – Improve existing prompts without changing their original meaning.
Categories – Choose from Coding, Writing, Study, and Marketing.
History – Automatically save generated prompts with search and clear options.
Saved Prompts – Save useful prompts for later.
Favorites – Keep your favorite prompts in one place.
Daily Streak – Track your daily activity.
Dark and Light Mode – Switch between themes.
Profile Settings – Update your personal details and password.
Data Control – Clear your prompts or delete your account.

## Tech Stack ->
- Frontend	HTML, CSS, Vanilla JavaScript
- Backend	Python, Flask
- Database	SQLite
- AI Engine	SandBase API (DeepSeek Model)

## Getting Started ->
1. Clone the Repository
```bash
git clone https://github.com/your-username/promptify.git
cd promptify
```

2. Install Dependencies
- bash
- pip install flask requests python-dotenv

3. Set Up Environment Variables
Create a .env file in the project folder and add the following:

env ->
- SANDBASE_API_KEY=your_sandbase_api_key_here
- FLASK_SECRET_KEY=your_random_secret_key_here

4. Run the Project
- bash
- python app.py

5. Open your browser and visit ->
- http://127.0.0.1:5000

## Project Structure
- text
promptify/
├── app.py
├── templates/
│   └── index.html
├── promptify.db
├── .env
└── README.md

## Security and Notes ->
- User passwords are securely stored using Werkzeug password hashing.
- The SQLite database is created automatically when the application runs for the first time.
- History, Saved Prompts, and Favorites include search functionality.
- Never upload your .env file or share your API keys publicly.
