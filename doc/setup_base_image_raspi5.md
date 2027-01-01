# Setup Base Image (Raspberry Pi 5)

**LATEST TESTED IMAGE (Debian 13 - Trixie)**
2026-12-24-raspios-trixie-arm64-lite.img

This will setup an image that works on both the Raspberry Pi 4 and 5.

1. Flash Using Raspberry Pi Images
   
   Settings
   - Enable SSH
   - Hostname: mynode.local
   - Username: admin
   - Password: bolt

2. Login as admin / bolt

3. Run `sudo raspi-config`

   - Update 8: Get latest configuration tool
   - System Options 1: Hostname -> mynode
   - System Options 1- > Boot Options -> Console
   - Localisation 5: Timezone -> US -> Central
   - Localisation 5: Keyboard
   - Advanced 6: Expand Filesystem
   - Exit by selecting <Finish>, and <No> as no reboot is necessary

4. Update OS

   ```sh
   sudo apt-get update
   sudo apt-get -y upgrade
   ```

5. Install some basics

   ```sh
   sudo apt-get -y install tmux
   ```

6. Sync

   ```sh
   sync
   sudo shutdown -h now
   ```

7. Make image now (if imaging)

    Final results:

     - Image with SSH access
     - Root user disabled
     - Default user admin with password bolt
