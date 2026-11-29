.PHONY: install check preview generate clean

install:
	python -m pip install -e .
	python -m playwright install chromium

check:
	python -m kvg check

preview:
	python -m kvg preview

generate:
	python -m kvg generate

clean:
	rm -rf output/frames output/*.mp4 output/*.jpg output/*.png
