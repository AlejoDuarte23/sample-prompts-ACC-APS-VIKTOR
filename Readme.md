# VIKTOR AI Builder Prompts for APS/ACC Integration

This repository contains ready-to-use prompts for the VIKTOR AI Builder to create BIM applications that integrate with Autodesk Platform Services (APS) and Autodesk Construction Cloud (ACC). Each folder includes the prompt text, reference documentation, and the generated application code.

## Prerequisites

Before using these prompts, ensure you have:
- A VIKTOR account with access to the AI Builder
- An APS application set up as a "Traditional Web App"
- An OAuth2 integration configured in VIKTOR (refer to the [VIKTOR APS integration docs](https://docs.viktor.ai/docs/create-apps/software-integrations/autodesk-platform-services/))
- Your APS application registered within ACC with the AEC Data Model API activated

## How to Use

1. Navigate to the [AI Builder](https://docs.viktor.ai/docs/app-builder/) in your VIKTOR environment
2. Copy the prompt from the desired use case folder
3. Attach any referenced PDF files when prompted
4. Update the OAuth2 integration name to match your setup
5. Let the AI Builder generate your application

## Available Prompts


### 1. Quantity Take-Off
**Folder:** `quantity-take-off/`

Generate a table of all categories and their count in a Revit model (for counts > 2).

```plaintext
Create an application that allows me to select and view a Revit model. The application must generate a table of all "Categories" and their count in the model if the count is greater than 2. Use the attached PDF to format the GraphQL queries and ensure the queries match exactly the ones shown in the PDF. I have already set up an OAuth2 integration named "aps-integration-viktor"
```

**Files included:**
- `Prompt - Get Categories Take off.md` - The prompt text
- `Prompt - Get Categories Take off.pdf` - Reference documentation for GraphQL queries
- `app.py` - Generated application code

**Follow-up prompt:**
```plaintext
Now create a pie chart that shows the distribution of families inside the "Doors" Category based on count.
```

### 2. Structural Framing Schedule
**Folder:** `structural-schedule/`

List all families in the "Structural Framing" category and calculate total length for each family name.

```plaintext
Create an application that allows me to select and view a Revit model. The application must list all families in the "Structural Framing" category and calculate the total length for each Family Name in a table. Use the attached reference information from Autodesk Construction Cloud (ACC) and the AEC Data Model to build it. Use the attached PDF to format the GraphQL queries and ensure the queries match exactly the ones shown in the PDF. I have already set up an OAuth2 integration named "aps-integration-viktor".
```

**Files included:**
- `Prompt - Structural Framing Schedule.md` - The prompt text
- `Prompt - Structural Framing Schedule.pdf` - Reference documentation for GraphQL queries
- `app.py` - Generated application code

### 3. Filter Piping System
**Folder:** `filter-piping-system/`

Generate a table of pipe elements with diameter greater than a specified input value.

```plaintext
Create an application that allows me to select and view a Revit model. The application must generate a table that lists all pipe elements that have a diameter greater than an input value. Use the queries and remarks from the attached markdown file.
```

**Files included:**
- `Prompt - Filter a Piping System.md` - The prompt text and GraphQL queries
- `Prompt - Filter a Piping System.pdf` - Reference documentation
- `app.py` - Generated application code

## Getting Started

1. Choose a use case folder
2. Open the markdown file to view the prompt
3. Copy the prompt text
4. In the VIKTOR AI Builder, paste the prompt and attach the corresponding PDF file
5. Update the OAuth2 integration name to match your setup (e.g., replace "aps-integration-viktor" with your integration name)
6. Let the AI Builder generate your application

## Additional Resources

- [VIKTOR AI Builder Documentation](https://docs.viktor.ai/docs/app-builder/)
- [VIKTOR APS Integration Guide](https://docs.viktor.ai/docs/create-apps/software-integrations/autodesk-platform-services/)
- [AEC Data Model API Documentation](https://aps.autodesk.com/en/docs/aecdatamodel/v1/developers_guide/overview/)

