# Setup AIChat for DIY Customer Support: Save $100/month with this Free Guide
Get started with AIChat and reduce your customer support costs with these easy steps.

## What you need
- AIChat open-source software (free)
- A server to host AIChat (under $5/month, e.g., DigitalOcean or AWS)
- A domain name (optional, but recommended for custom setup)
- Basic computer skills (no coding required)

## Steps to Setup AIChat
1. **Download AIChat**: Go to the AIChat GitHub repository and download the latest version.
2. **Create a server**: Sign up for a cloud server provider like DigitalOcean (starts at $5/month) or AWS (starts at $3.50/month).
3. **Install Docker**: Follow the official Docker installation guide for your server operating system.
4. **Run AIChat**: Open a terminal and run `docker run -d -p 8080:8080 aichat/aichat` to start the AIChat container.
5. **Configure AIChat**: Access AIChat at `http://your-server-ip:8080` and follow the on-screen instructions to set up your AI agent.
6. **Parse custom documents**: Upload your custom documents (e.g., PDFs, DOCX files) to AIChat and configure the parser settings as needed.
7. **Test your setup**: Verify that AIChat is working correctly by testing its responses to common customer support queries.

## Common Mistakes and Fixes
- **Error: AIChat container not starting**: Check that Docker is installed and running correctly. Try restarting the container with `docker restart aichat`.
- **Issue: AIChat not parsing custom documents**: Ensure that the document parser settings are configured correctly. Check the AIChat documentation for troubleshooting guides.

## Next Step
Follow @letagentswork for more tips on using AIChat and other DIY customer support tools.