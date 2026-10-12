# Contributing to CoreTax Auto

Thank you for your interest in contributing to CoreTax Auto!

## Development Setup

1. Fork the repository
2. Clone your fork: `git clone https://github.com/yourusername/coretax-auto.git`
3. Create a virtual environment: `python -m venv venv`
4. Activate it: `venv\Scripts\activate` (Windows) or `source venv/bin/activate` (Linux/Mac)
5. Install dependencies: `pip install -r requirements.txt`
6. Install Playwright: `playwright install chromium`

## Code Style

- Follow PEP 8 guidelines
- Use type hints where applicable
- Add docstrings to all functions and classes
- Keep functions focused and single-purpose
- Use meaningful variable names

## Adding New Features

### Adding a New Action

1. Create a new file in `src/actions/`
2. Extend from `BaseAction` class
3. Implement the `execute()` method
4. Add the action to `ActionType` enum in `src/models/enums.py`
5. Update the GUI factory method in `src/gui/app.py`
6. Test thoroughly

Example:

```python
from src.actions.base_action import BaseAction
from src.utils.logger import log

class MyNewAction(BaseAction):
    def execute(self) -> bool:
        try:
            self.update_progress("Starting my action...", 0)
            # Your implementation here
            self.update_progress("Completed!", 100)
            return True
        except Exception as e:
            log.error(f"Error: {e}")
            return False
```

## Testing

- Test all changes locally before submitting
- Ensure existing functionality still works
- Test with both proxy enabled and disabled
- Test all action types

## Submitting Changes

1. Create a new branch: `git checkout -b feature/my-feature`
2. Make your changes
3. Commit with clear messages: `git commit -m "Add feature X"`
4. Push to your fork: `git push origin feature/my-feature`
5. Create a Pull Request

## Reporting Bugs

When reporting bugs, include:
- Python version
- OS and version
- Steps to reproduce
- Expected vs actual behavior
- Log files from `logs/` directory
- Screenshots if applicable

## Feature Requests

For feature requests, please:
- Describe the use case
- Explain the expected behavior
- Provide examples if possible
- Consider implementation complexity

## Questions

For questions, open an issue with the "question" label.

Thank you for contributing!
