"""固定資料離線批次，標準輸出僅含一筆排程。"""
import argparse
from pathlib import Path
from contracts.v1.validate import BASE, SIM, Receiver, load, encode, time

def generate(path):
    receiver = Receiver()
    return receiver.accept(Path(path).read_bytes(),receiver.topic("schedule"),time(SIM["now"]))

def calculate(site, official_records, observations):
    # TODO B 核實座標與官方時間，依 T06、T07、T26 產生 v1.1 排程。
    raise NotImplementedError("尚無已核定田區與正式校正演算法")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture",default=BASE/"examples/valid/schedule.json")
    args = parser.parse_args()
    print(encode(generate(args.fixture)).decode())
