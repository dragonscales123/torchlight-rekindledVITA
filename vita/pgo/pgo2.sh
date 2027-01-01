# the Vita's own notes of its functions' shapes (.gcno)
cd ~/torchlight-vita/pgo; export VITASDK=~/vitasdk PATH=~/vitasdk/bin:$PATH; T=${PORT:?the folder with the patchers}/tools
python3 $T/pgo_objects.py $PWD/arm - "-fprofile-generate -ftest-coverage" ../build-ogre ../build-game
