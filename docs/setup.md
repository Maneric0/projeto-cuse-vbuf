# Preparar a VM Ubuntu 22.04 (VirtualBox)

Só é necessário para quem ainda não tem a máquina virtual. Com a VM pronta, siga o passo a
passo do `README.md`.

1. Instale o **VirtualBox 7.x** (virtualbox.org) e o **7-Zip** (7-zip.org).
2. Extraia `Ubuntu_22.04_VB.7z` para uma pasta fixa, ex.: `C:\VMs\Ubuntu2204\`. São dois
   arquivos (~10 GB): `Ubuntu_22.04_VB_LinuxVMImages.COM.vbox` e `....vdi`.
3. VirtualBox → **Máquina → Adicionar...** → escolha o `.vbox`.
4. **Configurações** da VM: Sistema → 4096 MB de RAM e 2 CPUs; Rede → NAT.
5. Inicie a VM. Login padrão do LinuxVMImages: usuário `ubuntu`, senha `ubuntu`.
6. A imagem é de 2022; atualize uma vez antes de usar:

   ```bash
   sudo apt update && sudo apt upgrade -y
   sudo reboot
   ```

Com Docker Desktop/WSL2 ativos no Windows, o VirtualBox roda sobre o Hyper-V (ícone de
tartaruga verde): funciona, mas fica mais lento.

Para levar o projeto para a VM sem Git, use a pasta compartilhada do VirtualBox
(Dispositivos → Inserir imagem de CD dos Adicionais para Convidado, instalar, reiniciar) e
copie a pasta para dentro da VM (passo 2, opção B, do `README.md`).
