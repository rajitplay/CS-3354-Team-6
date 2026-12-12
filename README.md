
# CS 3354 Team 6 — BookBridge

## Project
BookBridge is a campus textbook exchange system for UTD students. It allows students to list used textbooks, search for books they need, reserve books, and pay through a third-party payment service. Buyers and sellers arrange to meet on campus to exchange the books.

## Team
- Rajit Ravindran — Architecture and Model Designer
- Abhishek Vemuri — Tester
- Abran Garcia — Risk Manager
- Derrick Greene — Project Manager
- Steven Law — Analyst and Designer
- Noah Patel — Reviewer
- Logan Tavares — Repository and Integration Organizer/Reviewer

## Features Implemented
- User registration and login using local accounts with UTD email-format validation.
- Create, edit, and remove textbook listings.
- Search available textbooks by course, title, and ISBN.
- View textbook listing details and availability.
- Reserve textbooks using a 10-minute reservation period.
- Process payments through Stripe Hosted Checkout in test mode.
- Verify payment results on the server before marking a listing as Reserved.
- Prevent multiple buyers from successfully reserving the same listing.

## Instructions
- Requires Python 3.10 or newer, pip, and Git.
- Clone the repository:
- git clone https://github.com/rajitplay/CS-3354-Team-6.git
- Navigate into the project:
- cd CS-3354-Team-6
- Install the required dependencies:
- pip install -r src/app/requirements.txt
- Configure environment variables:
- Copy .env.example to .env in the repository root.
- Add the required application secret key and Stripe test-mode secret key. Keep your .env file private and never commit credentials to GitHub.
- Running the Application
- Navigate to the source directory:
- cd src
- Start the Flask application:
- flask --app app run --port 5001
- Open the application in your browser:
- http://127.0.0.1:5001
- Register using an email address with the @utdallas.edu domain.

## Repository Layout
- `CS-3354-Team-6/` 
- | 
- |-- `docs/` 
- |   |-- `elicitation/` 
- |   |-- `p2/` 
- |   |-- `P2 Link/`
- |   |-- `ai-use-log.md` 
- |   |-- `payment-feasibility.md` 
- |   |-- `team-plan.md` 
- | 
- |-- `spikes/` 
- |   |-- `S-01-stripe/` 
- |      |-- `README.md` 
- | 
- |-- `src/` 
- |   |-- `app/` 
- |      |-- `blueprints/` 
- |      |-- `services/` 
- |      |-- `templates/` 
- |      |-- `__init__.py` 
- |      |-- `config.py` 
- |      |-- `extensions.py` 
- |      |-- `models.py` 
- |      |-- `order_manager.py` 
- |      |-- `requirements.txt` 
- |      |-- `run.py` 
- |   |-- `.gitkeep` 
- | 
- |-- `tests/` 
- |      |-- `manual/` 
- |      |-- `test_listings.py` 
- | 
- |-- `.env.example` 
- |-- `.gitignore`
- |-- `README.md` 
- |-- `devlog`

## Conventions
Team members should use separate branches for their work and submit pull requests for review before merging into main. GitHub issues are used to track tasks and individual contributions.

The team discusses decisions together and uses a majority vote when agreement cannot be reached. The project manager breaks ties.

## Project Status
P1: Requirements and project planning.
P2: Analysis, high-level design, and payment feasibility testing.
P3: Planned implementation and testing.


