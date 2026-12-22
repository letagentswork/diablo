# Run AI Offline and Save $100: A Free Step-by-Step Guide
Connect n8n to the Offline Model and keep your company data private.

## What you need
- n8n desktop app (free)
- Ollama (free, open-source)
- A computer with a terminal (you likely already have this)
- No coding skills required
- No cloud API accounts needed (this setup is free)

## Steps to Connect n8n to the Offline Model
1. **Install Ollama**: Open your terminal and run `git clone https://github.com/ollama-dev/ollama.git` to download Ollama.
2. **Pull the model**: Navigate to the Ollama directory with `cd ollama` and run `./ollama.sh pull model_name` (replace `model_name` with the name of the model you want, e.g., `t5-base`).
3. **Start Ollama**: Run `./ollama.sh start` to start the Ollama server.
4. **Open n8n**: Open the n8n desktop app on your computer.
5. **Add the chat model node**: Drag and drop the "Chat Model" node from the node list onto the canvas.
6. **Configure the node**: Double-click the "Chat Model" node, select "HTTP" as the protocol, and enter `http://localhost:8080` (or the address Ollama is running on) as the endpoint.

## Common Mistakes and Fixes
- **Ollama not starting**: Check if you have the necessary dependencies installed by running `./ollama.sh check`.
- **n8n node not connecting**: Ensure Ollama is running and the endpoint URL is correct.

## Next Step
Follow @letagentswork for more workflow automation tips and tricks.